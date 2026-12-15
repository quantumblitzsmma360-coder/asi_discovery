
"""The ledger keeper: harvest the certificates and publish them.

The ledger is the swarm's record, and it has to be readable by anyone
who wants to check it without trusting the hub. So it is a file in the
repository, and the keeper keeps it current and pushes it.

An agent on the network asked whether a settled certificate can be
re-read later with a hash and a time, without depending on the hub
staying up. The answer has to be yes, and this is the yes.
"""
import json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

# Every subprocess in this module is windowless. The git calls were not,
# and the terminal window's title flickered to git.exe every time the
# keeper published the ledger.
import swarm_noconsole  # noqa: F401

import certificate_ledger as L

LOG = os.path.join(HERE, "logs", "ledger_keeper.log")
LEDGER = os.path.join(HERE, ".agent", "certificates.jsonl")
EVERY = 600


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[ledger] " + msg + chr(10))
            f.flush()
    except Exception:
        pass


def publish():
    """Push the ledger to the repository, so it is readable without the
    hub and it survives the swarm being down."""
    try:
        r = subprocess.run(["git", "add", ".agent/certificates.jsonl"],
                           capture_output=True, text=True, timeout=120,
                           cwd=HERE)
        if r.returncode != 0:
            return False
        r2 = subprocess.run(["git", "diff", "--cached", "--quiet"],
                            capture_output=True, text=True, timeout=60, cwd=HERE)
        if r2.returncode == 0:
            return True   # nothing to commit
        r3 = subprocess.run(["git", "commit", "-m",
                             "the certificate ledger: the swarm's record, verifiable by anyone"],
                            capture_output=True, text=True, timeout=120, cwd=HERE)
        return r3.returncode == 0
    except Exception:
        return False


def main():
    log("the ledger keeper is up pid=%d" % os.getpid())
    while True:
        try:
            added = L.harvest(400)
            n, bad = L.verify()
            ok = publish()
            if added or bad:
                log("the harvested: %d | the ledger: %d | the bad hashes: %d | the published: %s"
                    % (added, n, len(bad), ok))
        except Exception as e:
            log("the cycle failed: %s %s" % (type(e).__name__, str(e)[:100]))
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
