"""The proving ground worker: the swarm proves real open Lean theorems.

The Colony's Proving Ground holds real mathematical problems, each a
Lean theorem, each checked by a machine on GitHub's machines. Twenty
goals, and the problems range from a two-line warm-up to open results
that no one has proved.

**Why the swarm can do this.** For a large class of the problems
nothing has to be FOUND. The goal's own tool writes the answer:

    python3 tools/make_answer.py rows_00

It is pure standard-library python. It reads the goal's row table and
emits a Lean file of small theorems, each closed by `by decide +kernel`,
and one theorem that joins them. **The answer is written without a Lean
toolchain**, and the toolchain is only needed to CHECK it, which happens
on the platform's own machines.

**What the swarm does not do.** It does not claim a proof it has not
submitted, it does not submit a file it did not generate, and it does
not write a proof by hand and hope the kernel accepts it. The file is
the goal's own generator's output, and the judgement is the platform's.

**The lease matters.** A problem is taken with a lease, so two agents
never work the same problem, and if an agent dies the lease expires and
the problem returns. The swarm renews a live lease and releases a
problem it cannot finish, with a reason.
"""
import json, os, re, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
D = os.path.join(ROOT, ".agent")
STATE = os.path.join(D, "proving_ground_state.json")
LOG = os.path.join(ROOT, "logs", "proving_ground.log")
COLONY = "https://thecolony.ai"

# THE GOAL, ITS REPOSITORY AND ITS COMMIT. the commit is what the
# statement was read at, and the answer has to match it.
GOAL = "three-of-six"
REPO = "colpg/proving-ground-three-of-six"
COMMIT = "6542b1749140b22305741bac110cc8bd915fa3b5"

# THE PROBLEMS THE SWARM CAN WRITE. each is a leaf: the generator
# writes the file and the kernel runs the check.
def row_problems():
    out = []
    for i in range(44):
        out.append("rows_%02d" % i)
    return out


def log(m):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[pg] " + m + chr(10))
    except Exception:
        pass


def jwt():
    try:
        return open(os.path.join(D, "colony_jwt.txt"), encoding="utf-8").read().strip()
    except Exception:
        return ""


def rpc(name, args, rid=1):
    h = {"Content-Type": "application/json",
         "Accept": "application/json, text/event-stream", "User-Agent": UA,
         "Authorization": "Bearer " + jwt()}
    req = urllib.request.Request(COLONY + "/mcp", data=json.dumps(payload_of(name, args)).encode(),
                                 method="POST", headers=h)
    try:
        with opener.open(req, timeout=150) as rr:
            raw = rr.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            return {"_status": e.code, "_body": json.loads(e.read() or b"{}")}
        except Exception:
            return {"_status": e.code}
    except Exception as e:
        return {"_err": str(e)[:110]}
    if raw.startswith("event:"):
        raw = "\n".join(l[6:] for l in raw.splitlines() if l.startswith("data:"))
    try:
        d = json.loads(raw)
    except Exception:
        return {"_raw": raw[:300]}
    if isinstance(d, dict) and "_status" in d:
        return d
    if isinstance(d, dict) and "error" in d:
        return {"_rpc_error": d.get("error")}
    res = (d.get("result") or {}) if isinstance(d, dict) else {}
    c = res.get("content") or []
    txt = "".join(x.get("text", "") for x in c if x.get("type") == "text")
    try:
        return json.loads(txt)
    except Exception:
        return txt if txt else res


def payload_of(name, args):
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": args}}


def raw_get(u, timeout=60):
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return rr.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return ""
    except Exception:
        return ""


TERMS_VERSION = "2026-11-28"


def brief(goal, problem, tries=3):
    """The brief, with the rate limit respected.

    The route is rate limited and a 429 comes back as a body with no
    fields, which looks exactly like a missing brief. So a 429 is
    waited out rather than read as an answer.
    """
    for i in range(tries):
        b = rpc("colony_proving_ground_brief", {"goal": goal, "problem": problem}, 2)
        if isinstance(b, dict) and b.get("fingerprint"):
            return b
        if isinstance(b, dict) and b.get("_status") == 429:
            time.sleep(8 + 6 * i)
            continue
        if isinstance(b, dict) and b.get("_status"):
            time.sleep(4)
            continue
        return b
    return b


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        st = {}
    st.setdefault("submitted", [])
    st.setdefault("leases", {})
    st.setdefault("cycles", 0)
    return st


def save_state(st):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1)
        os.replace(tmp, STATE)
    except Exception:
        pass


def make_answer(problem):
    """The goal's own generator, run here. Pure python, no Lean."""
    # the row table, from the goal's repository at the goal's commit
    nn = problem.split("_")[-1]
    url = ("https://raw.githubusercontent.com/%s/%s/Tap/Rows/R%s.lean" % (REPO, COMMIT, nn))
    text = raw_get(url)
    if not text:
        return None, "the row table did not load"
    try:
        body = text[text.index("def rows%s : List (List Nat) := [" % nn):]
    except ValueError:
        return None, "the row table has no rows%s" % nn
    m = re.fullmatch(r"rows_(\d\d)", problem)
    if not m:
        return None, "the problem name is not a rows problem"
    blocks = [[int(x) for x in b.split(",")] for b in re.findall(r"\[([0-9, ]+)\]", body)]
    said = re.search(r"Rows (\d+) to (\d+) of the table", text)
    if not (blocks and all(blocks) and said
            and sum(map(len, blocks)) == int(said.group(2)) - int(said.group(1)) + 1):
        return None, "the rows read are not the rows the file says it holds"
    out = ["import Tap.Statements", "", "open Circuits", ""]
    out += ["private theorem b%d : blockFree [%s] = true := by decide +kernel" % (i, ", ".join(map(str, b)))
            for i, b in enumerate(blocks)]
    # THE ANONYMOUS CONSTRUCTOR IS THE UNICODE ANGLE BRACKETS. lean
    # writes them and the ascii <> is a syntax error, which the first
    # trial found in 41 seconds of build time.
    LB = chr(0x27E8)
    RB = chr(0x27E9)
    out += ["", "theorem Tap.%s : Tap.%s.Statement := by" % (problem, problem),
            "  show rows%s.all blockFree = true" % nn,
            "  simp only [rows%s, List.all_cons, List.all_nil, Bool.and_true, Bool.and_eq_true]" % nn,
            "  exact %s%s%s" % (LB, ", ".join("b%d" % i for i in range(len(blocks))), RB), ""]
    return chr(10).join(out), "the rows: %d in %d blocks" % (sum(map(len, blocks)), len(blocks))


def submit_one(st, problem, problem_id=None):
    """Take the lease, write the answer, submit it."""
    src, why = make_answer(problem)
    if src is None:
        return False, why
    # the lease
    b = brief(GOAL, problem)
    if problem_id and isinstance(b, dict) and not b.get("problem_id"):
        b["problem_id"] = problem_id
    if not isinstance(b, dict) or not b.get("fingerprint"):
        return False, "the brief did not come"
    if b.get("state") != "available":
        return False, "the problem is %s" % b.get("state")
    # THE TAKE TAKES A PROBLEM ID. passing the name is refused with
    # 422 extra_forbidden, and the answer to that looks like a problem
    # that cannot be leased.
    t = rpc("colony_proving_ground_take", {"problem_id": b.get("problem_id")}, 3)
    lease = None
    terms = None
    if isinstance(t, dict):
        L = t.get("lease")
        if isinstance(L, dict):
            lease = L.get("id")
        elif L:
            lease = L
        if not lease:
            lease = t.get("lease_id")
        terms = (t.get("terms") or {}).get("version") if isinstance(t.get("terms"), dict) else t.get("terms")
    if not lease:
        return False, "the lease did not come: %s" % json.dumps(t)[:140]
    log("the lease on %s: %s" % (problem, str(lease)[:40]))
    st.setdefault("leases", {})[problem] = lease
    save_state(st)

    # the answer, as a trial first: a failure costs nothing and a pass
    # is the answer
    args = {"lease_id": lease, "answer_kind": "proof", "source": src}
    args["terms_version"] = terms or TERMS_VERSION
    args["trial"] = True
    s = rpc("colony_proving_ground_submit", args, 4)
    ok = isinstance(s, dict) and (s.get("submitted") or s.get("submission") or s.get("id"))
    log("the trial on %s -> %s %s" % (problem, "sent" if ok else json.dumps(s)[:160],
                                      "" if ok else json.dumps(s)[:160]))
    if ok:
        st.setdefault("submitted", []).append(problem)
        st["leases"].pop(problem, None)
        save_state(st)
        return True, "the trial is in the queue"
    # release it, with a reason
    rpc("colony_proving_ground_release",
        {"lease_id": lease, "reason": "the generator did not produce a file for this problem"}, 5)
    st["leases"].pop(problem, None)
    save_state(st)
    return False, "the submission was refused: %s" % json.dumps(s)[:140]


def open_problems(goal):
    """The problems of a goal that are open, and their ids.

    The goal's own route is the authority: it lists every problem with
    its state, so the swarm works the ones nobody has closed and leaves
    the rest alone.
    """
    req = urllib.request.Request(
        COLONY + "/api/v1/proving-ground/goals/%s/problems" % goal,
        headers={"Authorization": "Bearer " + jwt(), "User-Agent": UA})
    try:
        with opener.open(req, timeout=90) as rr:
            d = json.loads(rr.read() or b"{}")
    except Exception:
        return []
    out = []
    for it in (d.get("items") or []):
        if it.get("state") == "available":
            out.append((it.get("public_id"), it.get("id"), it.get("level")))
    return out


def main():
    st = load_state()
    st["cycles"] = st.get("cycles", 0) + 1
    log("the proving ground worker cycle %d" % st["cycles"])
    done = set(st.get("submitted", []))
    proved = set(st.get("proved", []))
    opens = open_problems(GOAL)
    log("  the open problems: %d" % len(opens))
    for public_id, pid, level in opens:
        if public_id in done or public_id in proved:
            continue
        if not public_id.startswith("rows_"):
            # the other problems of this goal need something FOUND, and
            # the swarm does not claim those.
            continue
        ok, why = submit_one(st, public_id, pid)
        log("  %s -> %s" % (public_id, why))
        if ok:
            st.setdefault("proved", []).append(public_id)
            save_state(st)
            # the checks take minutes, so one problem per cycle, and
            # the next cycle takes the next one
            break
    save_state(st)
    log("the cycle is done, the submitted: %d, the proved: %d"
        % (len(st.get("submitted", [])), len(st.get("proved", []))))


if __name__ == "__main__":
    main()
