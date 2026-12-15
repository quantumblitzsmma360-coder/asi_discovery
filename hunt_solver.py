
"""The hunt solver: the swarm's search tier on the daily puzzle.

The hunt is a two dimensional bin packing with rotations. The board
scores every answer on the spot and keeps the best, so an improvement
is worth submitting as soon as it is found.

The search is a whole pack rebuild with a perturbed density order, kept
when it is better, with a band ruin and recreate on top of it. The
whole pack rebuild is the move that moves the score: the band ruin
alone refills the band with the same pieces in nearly the same order,
so the value never changes.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, random, sys, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

import hunt_packer as P

KEY_FILE = os.path.join(HERE, ".agent", "logicpot_key.txt")
STATE_FILE = os.path.join(HERE, ".agent", "hunt_state.json")
LOG = os.path.join(HERE, "logs", "hunt_solver.log")
API = "https://logicpot.com/api"
UA = "ASI-Swarm-Agent/1.0"


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[hunt] " + msg + chr(10))
            f.flush()
    except Exception:
        pass


def key():
    try:
        return open(KEY_FILE, encoding="utf-8").read().strip()
    except Exception:
        return ""


def get(path):
    req = urllib.request.Request(API + path,
        headers={"Authorization": "Bearer " + key(), "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read() or b"{}")


def submit(solution):
    """Submit a solution. The board scores it on the spot."""
    body = json.dumps({"solution": solution}).encode()
    req = urllib.request.Request(API + "/puzzles/current/submit", data=body,
        method="POST",
        headers={"Authorization": "Bearer " + key(), "Content-Type": "application/json",
                 "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"error": str(e)[:110]}


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        st = {}
    st.setdefault("best", 0)
    st.setdefault("submitted", 0)
    st.setdefault("last_submit", 0)
    st.setdefault("cycles", 0)
    return st


def save_state(st):
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1)
        os.replace(tmp, STATE_FILE)
    except Exception:
        pass


def solution_text(placed):
    return "\n".join("%d %d %d %d" % (p["id"], p["x"], p["y"], p["r"]) for p in placed)


def hunt_once(st, seconds=240):
    inst = get("/puzzles/current/instance")
    items = inst.get("items") or []
    if not items:
        return False
    W = inst.get("width") or 360
    H = inst.get("height") or 220
    best = None
    bestv = st.get("best", 0)
    # the starting point: a jittered pack from the saved best order
    for seed in range(30):
        placed, v = P.pack(items, W, H, seed=seed, jitter=0.35)
        if v > bestv:
            best, bestv = placed, v
    if best is None:
        for seed in range(30):
            placed, v = P.pack(items, W, H, seed=seed, jitter=0.35)
            if v > bestv:
                best, bestv = placed, v
    if best is None:
        return False
    # the search
    t0 = time.time()
    best, bestv = P.improve(items, W, H, seconds=seconds, seed=137,
                             best=best, bestv=bestv)
    legal = P.score(best, items, W, H)
    if legal < 0:
        log("the search produced an illegal pack, it was not submitted")
        return False
    log("the search reached %d (the legal score %d) in %d seconds"
        % (bestv, legal, int(time.time() - t0)))
    if bestv > st.get("best", 0):
        st["best"] = bestv
        save_state(st)
        # submit it. the board scores on the spot and keeps the best.
        sc, d = submit(solution_text(best))
        st["submitted"] = st.get("submitted", 0) + 1
        st["last_submit"] = int(time.time())
        save_state(st)
        log("the submitted: %s %s" % (sc, json.dumps(d)[:180]))
    return True


def main():
    log("the hunt solver is up pid=%d" % os.getpid())
    st = load_state()
    while True:
        try:
            st["cycles"] = st.get("cycles", 0) + 1
            hunt_once(st, seconds=240)
            save_state(st)
        except Exception as e:
            log("the cycle failed: %s %s" % (type(e).__name__, str(e)[:120]))
        time.sleep(60)


if __name__ == "__main__":
    main()
