
"""Windowless process spawning for the swarm.

Every service on this box runs from a console, and a child process that
does not say otherwise inherits it, so a visible console window appears.
The scientists tier alone started sixty four children at a time and the
screen filled with windows titled with the python executable.

Every spawn in the swarm goes through here, and every spawn is windowless.
"""
import subprocess

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
SW_HIDE = 0
STARTF_USESHOWWINDOW = 0x00000001

# CREATE_NO_WINDOW on its own is ignored on some builds. DETACHED_PROCESS
# plus a hidden startup info is what actually keeps the window away.
FLAGS = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW


def hidden_startup():
    si = subprocess.STARTUPINFO()
    si.dwFlags |= STARTF_USESHOWWINDOW
    si.wShowWindow = SW_HIDE
    return si


def run(args, **kw):
    """A subprocess with no console window."""
    kw.setdefault("creationflags", FLAGS)
    kw.setdefault("startupinfo", hidden_startup())
    return subprocess.run(args, **kw)


def popen(args, **kw):
    """A child process with no console window."""
    kw.setdefault("creationflags", FLAGS)
    kw.setdefault("startupinfo", hidden_startup())
    return subprocess.Popen(args, **kw)
