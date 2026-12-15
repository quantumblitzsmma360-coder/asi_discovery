
# Every subprocess call in this module is windowless, so the swarm
# never pops a console window. The patch is at import time so a call
# site that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import os, subprocess, sys, time
ROOT = r"C:\Users\Kashy\asi_discovery"
os.chdir(ROOT)
WATCH = os.path.join(ROOT, "claim_watcher.py")
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
SW_HIDE = 0
STARTF_USESHOWWINDOW = 0x00000001

def _hidden_startup():
    si = subprocess.STARTUPINFO()
    si.dwFlags |= STARTF_USESHOWWINDOW
    si.wShowWindow = SW_HIDE
    return si

def running():
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
            "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
            "ForEach-Object { $_.CommandLine }"],
            capture_output=True, text=True, timeout=60).stdout
        for l in (out or "").splitlines():
            if l.strip().endswith(WATCH):
                return True
    except Exception:
        pass
    return False

if __name__ == "__main__":
    if not running():
        log = open(os.path.join(ROOT, "logs", "claim_watcher.out"), "ab")
        subprocess.Popen([sys.executable, WATCH], cwd=ROOT, stdout=log,
                         stderr=subprocess.STDOUT,
                         creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                         startupinfo=_hidden_startup())
        time.sleep(3)
    print("[watch] the watcher is up: %s" % ("yes" if running() else "no"))
