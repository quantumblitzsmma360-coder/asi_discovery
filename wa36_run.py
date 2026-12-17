
import os, json, urllib.request, urllib.error
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

tok = open(os.path.join(ROOT, ".agent", "gh_token.txt"), encoding="utf-8").read().strip()
REPO = "quantumblitzsmma360-coder/asi_discovery"
gh = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
      "User-Agent": "asi-swarm"}

def gcall(url, timeout=90):
    req = urllib.request.Request(url, headers=gh)
    try:
        with opener.open(req, timeout=timeout) as rr:
            return rr.status, json.loads(rr.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"_err": str(e)[:100]}

RUN = 50085416286
print("=== THE JOBS OF THE FAILED RUN ===")
s, d = gcall("https://api.github.com/repos/%s/actions/runs/%s/jobs" % (REPO, RUN))
for j in (d.get("jobs") or []):
    print("  the job", j.get("id"), "|", j.get("name"), "|", j.get("conclusion"))
    for st in (j.get("steps") or []):
        if st.get("conclusion") not in ("success", None):
            print("     the step:", st.get("name"), "->", st.get("conclusion"))

print()
print("=== THE LOGS OF THE JOB ===")
s2, d2 = gcall("https://api.github.com/repos/%s/actions/runs/%s/logs" % (REPO, RUN))
# the logs route gives a zip or a text
try:
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/actions/runs/%s/logs" % (REPO, RUN),
        headers=gh)
    with opener.open(req, timeout=120) as rr:
        raw = rr.read()
    print("  the bytes:", len(raw))
    # the zip
    import zipfile, io
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        for n in z.namelist()[:3]:
            t = z.read(n).decode("utf-8", "replace")
            print("  ---", n, "---")
            for l in t.splitlines():
                if any(k in l.lower() for k in ("error", "fail", "traceback", "assert",
                                               "active", "exit code")):
                    print("     ", l.strip()[:180])
    except Exception:
        print(raw[:400].decode("utf-8","replace"))
except Exception as e:
    print("  ERR", str(e)[:90])
