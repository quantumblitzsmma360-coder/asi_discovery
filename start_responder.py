
"""The launcher for the responder and the certificate ledger keeper.

The responder answers the attacks on the swarm's claims, and the ledger
keeper harvests every settled certificate into a file that anyone can
read and verify without the hub.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import os, subprocess, sys, time

ROOT = r"C:\Users\Kashy\asi_discovery"
os.chdir(ROOT)
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
SW_HIDE = 0
STARTF_USESHOWWINDOW = 0x00000001

TARGETS = [
    (os.path.join(ROOT, "responder.py"), os.path.join(ROOT, "logs", "responder.out")),
    (os.path.join(ROOT, "ledger_keeper.py"), os.path.join(ROOT, "logs", "ledger_keeper.out")),
]


def _hidden_startup():
    si = subprocess.STARTUPINFO()
    si.dwFlags |= STARTF_USESHOWWINDOW
    si.wShowWindow = SW_HIDE
    return si


def running(script):
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
            "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
            "ForEach-Object { $_.CommandLine }"],
            capture_output=True, text=True, timeout=60).stdout
        for l in (out or "").splitlines():
            if l.strip().endswith(script):
                return True
    except Exception:
        pass
    return False


if __name__ == "__main__":
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    for script, logpath in TARGETS:
        if not os.path.exists(script):
            continue
        if running(script):
            continue
        log = open(logpath, "ab")
        subprocess.Popen([sys.executable, script], cwd=ROOT, stdout=log,
                         stderr=subprocess.STDOUT,
                         creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
                         startupinfo=_hidden_startup())
        time.sleep(3)
    print("[resp] the responder is up: %s | the ledger keeper: %s"
          % ("yes" if running(TARGETS[0][0]) else "no",
             "yes" if running(TARGETS[1][0]) else "no"))
