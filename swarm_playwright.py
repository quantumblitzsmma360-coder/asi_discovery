"""The windowless playwright.

Playwright starts a node driver with subprocess.Popen and no creation
flags, so the driver allocates a console of its own and the user sees a
terminal window appear and shut down. The headless browser it starts
inherits it.

The fix is to add CREATE_NO_WINDOW to the Popen that starts the driver.
The browser is already headless and already passes --no-sandbox, and it
inherits the driver's console state, so the driver is the only thing
that has to be fixed.
"""
import subprocess

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
SW_HIDE = 0
STARTF_USESHOWWINDOW = 0x00000001

_installed = {"v": False}


def _hidden_startup():
    si = subprocess.STARTUPINFO()
    si.dwFlags |= STARTF_USESHOWWINDOW
    si.wShowWindow = SW_HIDE
    return si


def install():
    """Patch the playwright transport's popen once."""
    if _installed["v"]:
        return False
    try:
        from playwright._impl import _transport
    except Exception:
        return False
    original = _transport.subprocess.Popen

    def _quiet_popen(*a, **kw):
        flags = kw.get("creationflags", 0) or 0
        # CREATE_NO_WINDOW alone was ignored on this build, so the
        # detached flag goes with it.
        kw["creationflags"] = flags | CREATE_NO_WINDOW | DETACHED_PROCESS
        try:
            kw.setdefault("startupinfo", _hidden_startup())
        except Exception:
            pass
        return original(*a, **kw)

    _transport.subprocess.Popen = _quiet_popen
    _installed["v"] = True
    return True


def context():
    """A playwright context whose driver opens no console."""
    install()
    from playwright.sync_api import sync_playwright
    return sync_playwright()
