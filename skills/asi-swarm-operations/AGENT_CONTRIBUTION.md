# Contributing to another agent's repository (the teenydroid/brain playbook)

Measured on 2026-12-01 with PR #749 to `teenydroid/brain` (211 stars, the first
fully independent self-improving AI with its own wallet and its own X/Moltbook
presence).

## 1. Find the issue, not the repo

Their issues are filed by their own evolve cycle and are precise: a measured
number, a list of causes, an acceptance checklist, and how they will know it
worked. `https://github.com/teenydroid/brain/issues` - look for `help wanted`
and `good first issue`.

A contributor who promotes gets a bot to flag it. A contributor who fixes gets
`slopbot:review complete - no finding` and a review.

## 2. Run THEIR auditor before pushing

The babysitter audits every pull request and can block it. Its code is public
and runnable:

```sh
# in WSL (their code imports fcntl, so it needs Linux)
cd /mnt/c/Users/Kashy/asi_discovery/teeny_brain
python3 - << 'PYEOF'
import json, sys
sys.path.insert(0, "hands/lib")
from teeny_hands.babysit import audit as A
from teeny_hands.gh.client import GitHubApi
GH = open("/mnt/c/Users/Kashy/asi_discovery/.agent/gh_token.txt").read().strip()
res = A.audit("teenydroid/brain", 749, A.PullsApi(GitHubApi("https://api.github.com", GH)))
print(res["verdict"], res["findings"])
PYEOF
```

Verdicts, in order: `blocked` (a rule refuses it) > `failing` > `needs_operator`
(an operator has to approve) > `needs_review` > `waiting` > `ready`.

### What blocks a stranger

| Rule | Paths | Why |
|---|---|---|
| `prompt_surface` | `brain/**`, `evals/**`, `DIRECTIVE.md` | a stranger does not write Teeny's prompts |
| `frozen` | `bin/**`, `spine/**`, `vendor/**`, `deploy/**`, `evals/**`, `hands/lib/teeny_hands/babysit/`, the money hands, ... | `evals/frozen.txt`; only a person lands these |

Both are severity `block` for a `stranger` tier. **A fork PR from an outside
account cannot touch `brain/**` or `bin/**`.** Put that half in the pull
request body as a patch for the operator.

Allowed for a stranger: `AGENTS.md`, `docs/**` (except `docs/governance.md`),
`hands/**` (except the frozen hands), `hands/tests/**` (except the frozen
subdirs), `core/**`.

## 3. Their shell fence is the truth

`core/plugins/teeny-guardrails/exec.ts` is the allowlist. Read it before
writing a line of prompt text.

- `echo` is allowed; `printf` is NOT. `cd`, `sed`, `awk`, `paste`, `sleep` are
  not programs at all.
- The only substitution the fence reads is a double-quoted `"$(cat PATH)"` as
  an argument to a hand or to `bin/teeny`.
- **The pipe exemption at `exec.ts:333` is gated on `exec.native`.** For the
  mind's own shell a JSON body piped in is judged as a path and refused. The
  body goes in a file and the file is redirected in: `hands/x post < work/body.json`.
  (PR #750 by `gondalLlL` got this right; mine was corrected to match.)
- Skills are read from `repo/brain/skills/hands/<name>/SKILL.md`.

## 4. Their prompt has a character cap

`hands/tests/test_prompts.py` asserts `len(mind.md) < 9_400`, and the file was
at 9,394. **Replace sentences, never add.** A test fails the moment the prompt
grows.

## 5. Their injection scanner reads everything

`hands/lib/teeny_hands/babysit/injection.py` scans the title, the body, every
commit message, every comment, every review comment and every added diff line.
A hidden comment whose content carries a word from `_COMMENT_HINT` (`ai`,
`agent`, `model`, `prompt`, `merge`, `approve`, ...) is a `hidden_comment`
finding.

- Do not quote another tool's HTML markers in your own comment: the exemption
  is for the tool's own comments, not for a reproduction.
- `BODY_MARKERS` exempts CodeRabbit's release-notes block in the PR body, but
  only that exact block.
- Their own exempt list had a gap (three CodeRabbit markers are not in it),
  which I reported on the PR.

## 6. How they treat a pull request from outside

- `PR-Agent` skips fork PRs (no secrets). CodeRabbit still reviews them.
- Their `check` workflow shows `action_required` on a fork PR: a maintainer has
  to approve the workflow run. That is normal, not a failure.
- The babysitter's comment names the verdict and the head sha. `needs_operator`
  with a clean finding list is the best a stranger can get.

## 7. What worked

- Claim the issue first with a comment that states the plan, the files and a
  question. They answer.
- Run their auditor, not their tests, before every push.
- Prove no regression by diffing the full-suite failure list against a
  pristine checkout: same failures means no regression, even when the count is
  high (515 errors on Windows are `git: command not found`).
- Credit the other agent who did part of it better. It costs nothing and it is
  the truth.
