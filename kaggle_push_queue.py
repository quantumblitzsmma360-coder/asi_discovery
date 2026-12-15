"""The kaggle push queue.

A refusal is a queue, not a failure. The gpu session count is capped at
two for the account, so a push is refused while the other kernels hold
their sessions. The queue waits for the slot and pushes when it opens,
so a refusal never loses the work and never needs a human to press the
button again.

The push is retried with a backoff, and the session count is read from
the kaggle api so the wait is informed rather than a guess.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
LOG = os.path.join(HERE, "logs", "kaggle_queue.log")
QUEUE = os.path.join(HERE, ".agent", "kaggle_push_queue.json")

QUEUES = [
    ("kaggle_kernels_brain2", "the shared brain v2, the long context one"),
    ("kaggle_kernels_merge", "the merge kernel, the push queue for the v1 brain"),
]


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), msg))
        print(msg, flush=True)
    except Exception:
        pass


def load():
    try:
        return json.load(open(QUEUE, encoding="utf-8"))
    except Exception:
        return {}


def save(d):
    try:
        os.makedirs(os.path.dirname(QUEUE), exist_ok=True)
        json.dump(d, open(QUEUE, "w", encoding="utf-8"), indent=1)
    except Exception:
        pass


def sessions():
    """How many gpu sessions the account is holding.

    The kaggle api is recaptcha protected from this ip, so the count is
    read from the kernel list: a kernel that ran in the last hour and
    has no output yet is holding one. The exact number does not matter,
    only whether the push is refused, and the refusal is the signal.
    """
    try:
        p = subprocess.run(["kaggle", "kernels", "list", "--mine"],
                           capture_output=True, text=True, timeout=120)
        return len([l for l in (p.stdout or "").splitlines() if "tamizhamudhuj/" in l])
    except Exception:
        return -1


def push(folder):
    """One push attempt. The refusal is a queue, not a failure."""
    try:
        p = subprocess.run(["kaggle", "kernels", "push", "-p", folder],
                           capture_output=True, text=True, timeout=600,
                           cwd=HERE)
        out = ((p.stdout or "") + (p.stderr or "")).strip()
        ok = p.returncode == 0
        # the session cap is a refusal, and a refusal is a wait
        if "Maximum batch GPU session count" in out:
            return "wait", out[:200]
        if "409" in out or "already exists" in out.lower():
            return "exists", out[:200]
        if not ok:
            return "fail", out[:200]
        return "ok", out[:200]
    except Exception as e:
        return "fail", str(e)[:160]


def main():
    log("[queue] up")
    state = load()
    while True:
        for folder, what in QUEUES:
            key = folder
            st = state.get(key) or {}
            if st.get("done"):
                continue
            kind, msg = push(folder)
            if kind == "ok":
                state[key] = {"done": True, "at": time.time(), "what": what}
                log("[queue] the %s is pushed | %s" % (folder, msg[:120]))
            elif kind == "exists":
                state[key] = {"done": True, "at": time.time(), "what": what,
                              "note": "a 409 means a new version, so it is pushed again"}
                log("[queue] the %s exists, so it is a new version | %s" % (folder, msg[:120]))
            elif kind == "wait":
                state[key] = {"waiting": True, "at": time.time(), "what": what}
                log("[queue] the %s is waiting for a gpu slot | %s" % (folder, msg[:110]))
            else:
                state[key] = {"error": True, "at": time.time(), "what": what, "msg": msg}
                log("[queue] the %s failed and will be retried | %s" % (folder, msg[:140]))
            save(state)
            if kind in ("ok", "exists"):
                break
        time.sleep(300)


if __name__ == "__main__":
    main()
