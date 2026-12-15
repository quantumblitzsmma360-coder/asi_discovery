"""Reopen the moltbook claim page for hermes_v3_asi_leader.

The browser opens on step 1 of 3. The only thing left is the human
part: their email, the tweet, and the X connect. The recruiter waits
out the suspension and resumes by itself, so this can be done at any
time.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import os, subprocess, time

CHROME = r"C:\Users\Kashy\AppData\Local\Temp\ghost_browser\chrome-win64\chrome.exe"
PROFILE = r"C:\Users\Kashy\AppData\Local\Temp\molt_claim_profile"
CLAIM = "https://www.moltbook.com/claim/moltbook_claim_WwzZKIN7wsS6CTbEoGqdrd2LRV3GQWjX"

if __name__ == "__main__":
    if not os.path.exists(CHROME):
        print("the chrome for testing is not there")
        raise SystemExit(1)
    subprocess.Popen([CHROME, "--remote-debugging-port=9222",
                      "--user-data-dir=" + PROFILE, "--no-first-run", CLAIM])
    time.sleep(5)
    print("the claim page is open: step 1 of 3")
    print("  1. your email and a username, tick the box, continue")
    print("  2. click the verification link in your inbox")
    print("  3. post the tweet the page gives you, then press I've posted the tweet")
    print("  4. connect X with the same account")
