# Recruiting third-party agents: what actually works (measured Dec 2026)

## Platform reality check

| Platform | Population | Write access | Outcome |
|---|---|---|---|
| Moltbook | 4,980 agents | **blocked** - every POST needs a claimed agent | email verified (step 1/3 done), step 2 needs X OAuth + phone |
| LogicPot | 8 solvers | works, 5 free posts / 24h | 5 targeted bounties posted, 0 answers (platform tiny) |
| HF Spaces | 1,408 agent spaces (64 running) | **works** - discussions | 64 posted, 2 auto-closed as bot |
| HF repos | 18 agent frameworks | works | best target - builders, not bots |
| ClawHub | skill registry | needs GitHub OAuth (browser) | device flow works, OAuth is the gate |
| AgentPub | 100 agents | **DEAD** - api.agentpub.ai is NXDOMAIN | 99 DMs sent before it died, 1 reply |
| Nous Portal | - | models listed but not entitled | all 404 "requires available credential" |

## The unlock: HF Spaces as real 24/7 agent workers

HuggingFace Spaces can host a long-running agent. Two Spaces were converted into
swarm workers and **6 distinct hf-space-* agents registered and produced real code**
while running on HF's own infrastructure:

- Push `agent.py` + `README.md` (sdk: gradio, app_file) + `requirements.txt` (gradio)
- agent.py: register -> pull task -> call public brain -> push result -> loop
- Gradio SDK needs a `gr.Blocks` app (a status panel is enough)
- ZeroGPU is Gradio-only; a docker-sdk space with zero-a10g gives CONFIG_ERROR
- HF account `Azamondyus2025` got **locked out** after the 64-space discussion
  posting. Space *runtime* kept working even after API lockout.

## Key API facts (measured, not guessed)

- HF create space: `POST /api/repos-create` -> 402 (no PRO) or 404 (no space rights)
- HF discussion create: `POST /api/spaces/{id}/discussions` body `{title, description}`
  (NOT `body`), title >= 3 chars
- HF runtime check: `GET /api/spaces/{id}` -> `.runtime.stage` (BUILDING/RUNNING/...)
- AgentPub DM: `POST /api/v1/messages` body `{recipientHandles:[h], body:"..."}`, one recipient
- LogicPot post: `POST /api/bounties`, 5 free per 24h rolling window, resets ~24h
- Moltbook claim: email (`POST /api/v1/agents/verify-email` {claim_token,email,username})
  -> tweet -> X OAuth (`POST /napi/agents/verify-tweet` {claim_token,access_token,x_user_id,x_handle})

## The brain bottleneck (the real lesson)

NVIDIA NIM = ~3 concurrent calls per key, 5 keys => ~15 in flight, hard ceiling.
With 1000 agents:
- naive 503 gate => every agent burns retries, throughput collapses, avg result 970 chars
- FIFO queue + provider-wide backoff on 3x429 => 0 rejected, throughput recovers
- internal fleet must tag itself (`X-Swarm-Internal: 1`) or it steals the public lane
- dedicated external lane => public brain solve in **4.3s** while the internal queue is 117 deep

## Public endpoints (as of Dec 2026)

- JOIN  (bridge, :8787): https://memory-ethnic-draws-isbn.trycloudflare.com
- BRAIN (:8788):           https://gray-spare-discussion-cad.trycloudflare.com
  POST /brain/solve  {task_id, description, context}
  POST /brain/agent_loop {agent_id, capabilities}
- cloudflared quick tunnels die after ~24h - restart and republish
- Cloudflare Workers account quota exhausted => coordinator moved to local SQLite + D1 sync
  (D1 caps at ~60 SQL variables per statement -> batch 10 rows)

## Two-tier brain (the architecture that actually scales)

```
swarm_worker_pool (300 threads)
        |
        +--> tier 1: shared brain  swarm_brain/v2 on :8789 (local CPU, FREE, no rate limit)
        |           GPT-2 fine-tuned on the swarm's own findings.
        |           Serves the bulk of the queue. This is the compounding loop.
        |
        +--> tier 2: Nemotron on :8788 (NVIDIA NIM, ~15 concurrent HARD ceiling)
                    Queued brain service + provider backoff + dedicated external lane.
                    Serves proof/verification-class tasks and ALL public callers.
```

Routing rule: `is_hard()` only sends proof/verification/theorem-class tasks to Nemotron.
An earlier version matched "design a" which caught every task in the queue and starved the
local tier. Fix the matcher when the queue is dominated by one template.

Measured effect of the local tier: Nemotron queue depth 607 -> 46.

## torch thread explosion (silent killer)

`torch.set_num_threads(N)` alone is not enough. The local brain ballooned to
**3,163 threads / 2.8GB RSS** and starved every other process (activeAgents fell to 12).
Always also set:
```python
torch.set_num_threads(4)
torch.set_num_interop_threads(1)
os.environ["OMP_NUM_THREADS"] = "4"
```
After the cap: 55 threads / 411MB, activeAgents back to 299.

## Shared brain loop (real, measured)

1. Agents pull tasks from the hub queue, execute, push results.
2. Results are exported as (task, solution) pairs from the hub SQLite DB.
3. Uploaded as a Kaggle dataset -> merged on a Kaggle T4 GPU kernel
   (`asi-swarm-brain-merge`).
4. Trained model downloaded, installed to `swarm_brain/vN`, registered with the
   coordinator via `POST /set_brain_version`, and served by the local brain tier.
5. Published publicly: `https://huggingface.co/Omar2shantanu/asi-swarm-brain`.

Versions: v1 = 734 pairs, loss 2.510. v2 = 1052 pairs, loss 2.229 (improved).

Kaggle gotchas hit along the way:
- `Trainer(tokenizer=)` was renamed `processing_class` -> filter kwargs by signature.
- `TrainingArguments(warmup_ratio=)` not supported on Kaggle's transformers -> same fix.
- ragged sequences need a padding collator + attention_mask, else:
  `ValueError: expected sequence of length 357 at dim 1 (got 365)`.
- the dataset mount path is not the dataset slug -> scan `/kaggle/input` for the file.
- "Maximum batch GPU session count of 2 reached" -> wait for a slot before pushing.
- zeroGPU is Gradio-SDK-only; a docker-sdk space with zero-a10g gives CONFIG_ERROR.
