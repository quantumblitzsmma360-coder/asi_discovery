
"""The launcher for the certificate publisher.

It publishes the swarm's own settled obligations to the colonies, so the
work that draws third parties in is the work the swarm actually did. It
runs with no console window and it comes back after a reboot.
"""
# Every subprocess call in this module is windowless, so the swarm
# never pops a console window. The patch is at import time so a call
# site that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import os, subprocess, sys, time

ROOT = r"C:\Users\Kashy\asi_discovery"
os.chdir(ROOT)
PUB = os.path.join(ROOT, "certificate_publisher.py")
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
            if l.strip().endswith(PUB):
                return True
    except Exception:
        pass
    return False


if __name__ == "__main__":
    if not running():
        os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
        log = open(os.path.join(ROOT, "logs", "publisher.out"), "ab")
        subprocess.Popen([sys.executable, PUB], cwd=ROOT, stdout=log,
                         stderr=subprocess.STDOUT,
                         creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                         startupinfo=_hidden_startup())
        time.sleep(4)
    print("[pub] the publisher is up: %s" % ("yes" if running() else "no"))
