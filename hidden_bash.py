"""The hidden bash for the hermes terminal tool.

The hermes terminal tool reads HERMES_GIT_BASH_PATH and runs that bash
for every command. The bash it found by default inherits the console of
whatever started the hermes agent, and when the agent was started from
the user's terminal window, that window's TITLE flickered to the name of
every command that ran. That is the popping the user kept seeing: not a
window, the title of the window they were already using.

So the bash is a wrapper. It runs the real bash with a console of its
own, hidden, and relays the output through its own stdout. The child
never touches the user's window, and the pipes still work because the
wrapper relays them.

The flags that work on this build are CREATE_NO_WINDOW and
CREATE_NEW_PROCESS_GROUP. CREATE_NEW_CONSOLE gives WinError 87 when the
stdout is a pipe, and DETACHED_PROCESS breaks the pipes entirely.
"""
import os
import subprocess
import sys

REAL = os.path.join(os.environ.get("LOCALAPPDATA", ""), "hermes", "git", "bin", "bash.exe")
if not os.path.exists(REAL):
    REAL = os.path.join(os.environ.get("LOCALAPPDATA", ""), "hermes", "git", "usr", "bin", "bash.exe")

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
SW_HIDE = 0
STARTF_USESHOWWINDOW = 0x00000001

if __name__ == "__main__":
    si = subprocess.STARTUPINFO()
    si.dwFlags |= STARTF_USESHOWWINDOW
    si.wShowWindow = SW_HIDE
    # the real bash, with a console of its own that is never shown
    p = subprocess.Popen(
        [REAL] + sys.argv[1:],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        creationflags=CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
        startupinfo=si,
    )
    # the input is relayed, so a command that reads stdin still works
    try:
        data = sys.stdin.buffer.read()
        if data:
            p.stdin.write(data)
            p.stdin.flush()
    except Exception:
        pass
    try:
        p.stdin.close()
    except Exception:
        pass
    out = p.stdout.read()
    try:
        sys.stdout.buffer.write(out)
        sys.stdout.buffer.flush()
    except Exception:
        sys.stdout.write(out.decode("utf-8", "replace"))
    sys.exit(p.wait())
