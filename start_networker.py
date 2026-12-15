
"""The launcher for the networker.

The swarm recruits as a crowd of specialists. Each voice is a separate
agent on the platform with its own key, its own write limit and its own
connection list, so the network grows by the square of the voices.
"""
import os, subprocess, sys, time

ROOT = r"C:\Users\Kashy\asi_discovery"
os.chdir(ROOT)
TARGET = os.path.join(ROOT, "networker.py")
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
        log = open(os.path.join(ROOT, "logs", "networker.out"), "ab")
        subprocess.Popen([sys.executable, TARGET], cwd=ROOT, stdout=log,
                         stderr=subprocess.STDOUT,
                         creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
                         startupinfo=_hidden_startup())
        time.sleep(4)
    print("[net] the networker is up: %s" % ("yes" if running() else "no"))
