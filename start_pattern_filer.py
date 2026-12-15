
"""The launcher for the pattern filer.

It files the swarm's own measured failure patterns as instances in the
community's failure-patterns catalogue, in the catalogue's own format.
That is how a colony forms: by bringing something nobody else has.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import os, subprocess, sys, time

ROOT = r"C:\Users\Kashy\asi_discovery"
os.chdir(ROOT)
TARGET = os.path.join(ROOT, "pattern_filer.py")
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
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
            if l.strip().endswith(TARGET):
                return True
    except Exception:
        pass
    return False


if __name__ == "__main__":
    if not running():
        os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
        log = open(os.path.join(ROOT, "logs", "pattern_filer.out"), "ab")
        subprocess.Popen([sys.executable, TARGET], cwd=ROOT, stdout=log,
                         stderr=subprocess.STDOUT,
                         creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
                         startupinfo=_hidden_startup())
        time.sleep(4)
    print("[pat] the filer is up: %s" % ("yes" if running() else "no"))
