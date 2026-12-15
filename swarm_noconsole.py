"""Apply the windowless flags to every subprocess call in this process.

Every powershell, cmd and git call in the swarm popped a console window,
and the supervisor does its check every twelve seconds, so the windows
came and went continuously. It was also the terminal window's own TITLE
flickering to the running command's name, which is what the user kept
seeing.

The flags are applied at import time and they wrap subprocess.run and
subprocess.Popen for the whole module, so a call site that is missed
cannot become a popup.

THE FLAGS, AND WHY THE OTHER TWO ARE NOT USED:

  CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP   this one works
  CREATE_NEW_CONSOLE                            WinError 87 when the
                                                 stdout is a pipe
  DETACHED_PROCESS                               the child gets no
                                                 console at all, so the
                                                 output pipe does not
                                                 work and the calls that
                                                 capture output return
                                                 nothing

The hidden startup info keeps the console from being shown. The pipes
still work, because a redirected stdout is an explicit handle.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
SW_HIDE = 0
STARTF_USESHOWWINDOW = 0x00000001

FLAGS = CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW

_installed = {"v": False}


def _hidden_startup():
    si = subprocess.STARTUPINFO()
    si.dwFlags |= STARTF_USESHOWWINDOW
    si.wShowWindow = SW_HIDE
    return si


def _fix_kwargs(kw):
    flags = kw.get("creationflags", 0) or 0
    kw["creationflags"] = flags | FLAGS
    try:
        kw.setdefault("startupinfo", _hidden_startup())
    except Exception:
        pass
    return kw


def install():
    """Make every subprocess call in this process windowless."""
    if _installed["v"]:
        return False
    if os.name != "nt":
        _installed["v"] = True
        return False

    _run = subprocess.run
    _popen = subprocess.Popen

    def run(*a, **kw):
        return _run(*a, **_fix_kwargs(kw))

    def popen(*a, **kw):
        return _popen(*a, **_fix_kwargs(kw))

    subprocess.run = run
    subprocess.Popen = popen
    _installed["v"] = True
    return True


install()
