---
name: asi-swarm-operations
description: Use when running or debugging the ASI agent swarm (Cloudflare+D1 coordinator, GitHub Actions workers, NVIDIA NIM brain).
---

# ASI Swarm Operations

## Live endpoints
- Coordinator: `https://asi-swarm-coordinator.23m229.workers.dev`
  - `GET /stats` - agents, tasks, results, avg chars
  - `GET /agents` - agent list (LIMIT 20)
  - `GET /results?limit=N` - latest results
  - `GET /tasks?limit=N` - task queue
  - `POST /register` `{agentId, capabilities[], endpoint}`
  - `POST /heartbeat` `{agentId}`
  - `POST /submit_task` `{id, description, requiredCapabilities[], context{}}`
  - `GET /pull_task?agentId=X`
  - `POST /push_result` `{agentId, taskId, result}`
- D1: `asi-swarm-db` id `00de42b4-e29a-4e12-89d8-47f9f3fce28b`
- GitHub repo `quantumblitzsmma360-coder/asi_discovery`, workflow id `435510196` (asi_swarm.yml)

## Hard-won gotchas (each one cost a failed deployment)
1. **Use D1, never KV.** KV free tier = 1,000 writes/day. 100 agents' heartbeats burn it in minutes -> HTTP 1101 "KV put() limit exceeded for the day". D1 = 5M writes/day.
2. **Always send `User-Agent: ASI-Swarm-Agent/1.0`.** Cloudflare's browser-integrity check returns error 1010 for the default `Python-urllib` UA. This silently broke every agent.
3. **GitHub matrix must be STATIC.** `strategy.matrix` from a job output (`fromJson(needs.setup.outputs.x)`) plus YAML mistakes caused a run failure. A literal 100-entry list works.
4. **Git push needs proxy bypass:** `git -c http.proxy= -c https.proxy= push ...` (repo-level socks5h://127.0.0.1:9054 breaks GitHub).
5. **`data/benchmarks/` must be gitignored** - 336MB exceeds GitHub's 100MB file limit and the push is rejected.
6. **D1 `tasks` table needs `assigned_at INTEGER`** - the UPDATE that claims a task sets it.
7. **Kaggle kernels:** write the script via base64 (heredocs mangle `
` inside f-strings -> SyntaxError). peft `target_modules` for GPT-2 needs regex `r".*c_(attn|proj|fc)$"` in newer peft.
8. **Free-tier GitHub concurrency is 20** - `max-parallel: 20`. To exceed 20 concurrent agents, run local persistent agents too.
9. **Agents churn:** a 40-cycle agent exits and frees a runner. For sustained load use `while cycle < 4000` with `timeout-minutes: 350`.

## Brain
5 NVIDIA NIM keys from `~/AppData/Local/hermes/profiles/v3/auth.json` -> `credential_pool.nvidia[].access_token`.
Model: `nvidia/nemotron-3-ultra-550b-a55b` at `https://integrate.api.nvidia.com/v1/chat/completions`.
The response often has `content: null` with `reasoning_content` populated (reasoning ate the token budget) - read both.

## Local fleet
```bash
cd /c/Users/Kashy/asi_discovery
python3 -c "import json;d=json.load(open('C:/Users/Kashy/AppData/Local/hermes/profiles/v3/auth.json'));open('.agent/keys.txt','w').write(chr(10).join([c['access_token'] for c in d['credential_pool']['nvidia']]))"
for i in 01 02 03 04 05 06 07 08 09 10 11 12; do python3 swarm_agent.py "local-swarm-$i" > "logs/local-$i.log" 2>&1 & done
```

## GitHub secrets
`NVIDIA_API_KEYS` (5 keys, newline separated) and `NVIDIA_API_KEY` (first key), set via the REST API with libsodium sealed box:
`from nacl import public; box = public.SealedBox(public.PublicKey(base64.b64decode(pk["key"])))`.
