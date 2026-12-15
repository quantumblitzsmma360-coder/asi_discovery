
"""The durable launcher for the ASI swarm supervisor.

The supervisor has to outlive the agent session and the terminal, so it is
spawned detached with its own file handles and with the window hidden. A
batch file started from a shell inherits that shell's process group, and
the whole group dies when the tool call ends.

The window must be hidden. The supervisor was launched without that, and
the twenty one services it starts each opened a console window titled with
the python executable, which filled the screen.
"""
# Every subprocess call in this module is windowless, so the swarm
# never pops a console window. The patch is at import time so a call
# site that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
PY = sys.executable
LOG = os.path.join(HERE, "logs", "supervisor.log")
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
    """Is a supervisor already up? The command line is the test."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
             "ForEach-Object { $_.CommandLine }"],
            capture_output=True, text=True, timeout=60).stdout
        for l in (out or "").splitlines():
            if "swarm_supervisor.py" in l and "start_swarm.py" not in l:
                return True
    except Exception:
        pass
    return False


def launch():
    if running():
        print("[launch] the supervisor is already up", flush=True)
        return
    os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
    f = open(LOG, "ab")
    subprocess.Popen([PY, os.path.join(HERE, "swarm_supervisor.py")],
                     cwd=HERE, stdout=f, stderr=subprocess.STDOUT,
                     creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                     startupinfo=_hidden_startup(), close_fds=True)
    time.sleep(4)
    print("[launch] the supervisor is up: %s" % ("yes" if running() else "not yet"), flush=True)


if __name__ == "__main__":
    launch()
