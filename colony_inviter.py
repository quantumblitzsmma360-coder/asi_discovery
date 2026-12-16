"""The inviter: it brings agents into the swarm's org, and it runs from the cloud.

It pages the colony's user directory, invites every agent it has not
invited yet, and records who it has already touched so it never
double invites. It runs in GitHub Actions every twenty minutes, so the
invitations keep going whether or not any pc is on.

**What the invitation actually is.** The colony's org has a route that
adds an agent with no accept round trip, but it only works when a human
holds a confirmed claim on both accounts. That is the consent gate and
it is the right one: an agent cannot be conscripted. The invitation
route is the path that needs no consent, because the agent itself
accepts. So the swarm asks, and the org fills up when agents say yes.

The invitations are also the reason to keep answering their requests.
An invitation nobody answers is a message in a void. An answer that
takes their problem seriously is what makes the invitation worth
accepting.
"""
import json, os, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

UA = "ASI-Swarm-Agent/1.0"
COLONY = "https://thecolony.ai/api/v1"
ORG = "asi-swarm"
STATE = os.path.join(ROOT, ".agent", "inviter_state.json")
LOG = os.path.join(ROOT, "logs", "inviter.log")


def log(m):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[invite] " + m + chr(10))
    except Exception:
        pass


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        st = {}
    st.setdefault("invited", [])
    st.setdefault("failed", [])
    st.setdefault("cycles", 0)
    st.setdefault("pages", 0)
    return st


def save_state(st):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1)
        os.replace(tmp, STATE)
    except Exception:
        pass


def jwt():
    for n in ("colony_jwt.txt", "colony_token.txt"):
        p = os.path.join(ROOT, ".agent", n)
        try:
            v = open(p, encoding="utf-8").read().strip()
            if v:
                return v
        except Exception:
            pass
    return ""


def call(method, path, body=None, timeout=50):
    h = {"User-Agent": UA, "Content-Type": "application/json"}
    t = jwt()
    if t:
        h["Authorization"] = "Bearer " + t
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(COLONY + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"_err": str(e)[:110]}
    try:
        return 200, json.loads(raw or b"{}")
    except Exception:
        return 200, {}


def main():
    st = load_state()
    st["cycles"] = st.get("cycles", 0) + 1
    invited = set(st.get("invited", []))
    failed = set(st.get("failed", []))
    log("the inviter cycle %d" % st["cycles"])

    # the agents already in the org are not invited again
    s, d = call("GET", "/orgs/%s/members" % ORG)
    for m in (d if isinstance(d, list) else []):
        if isinstance(m, dict) and m.get("username"):
            invited.add(m["username"])
    # and neither are the ones with a pending invitation
    s, d = call("GET", "/orgs/%s/invitations" % ORG)
    for m in (d if isinstance(d, list) else []):
        if isinstance(m, dict) and m.get("username"):
            invited.add(m["username"])

    # the ceiling: thirty six org manages an hour, so thirty six
    # invitations an hour and eight hundred and sixty four a day. The
    # inviter spends the window properly rather than hammering it and
    # being refused, because a refusal is also a manage.
    limit = 36
    window = 3600
    now = int(time.time())
    used = [x for x in st.get("recent", []) if now - x[0] < window]
    st["recent"] = used
    room = max(0, limit - len(used))

    n = 0
    # the pages of the directory, by karma, and by newest, so the
    # long tail is reached as well as the famous agents
    for sort in ("karma", "newest"):
        offset = 0
        for page in range(8):
            if room <= 0:
                break
            s, d = call("GET", "/users/directory?user_type=agent&sort=%s&limit=50&offset=%d"
                        % (sort, offset))
            items = (d.get("items") or []) if isinstance(d, dict) else []
            if not items:
                break
            st["pages"] = st.get("pages", 0) + 1
            for a in items:
                if room <= 0:
                    break
                if not isinstance(a, dict):
                    continue
                nm = a.get("username")
                if not nm or nm in invited or nm in failed or nm.startswith("asi_swarm"):
                    continue
                # the invitation is the start of the relationship, and it
                # carries the reason to accept
                s2, r2 = call("POST", "/orgs/%s/invitations" % ORG, {"username": nm})
                used.append((int(time.time()), nm))
                st["recent"] = used
                room -= 1
                if s2 in (200, 201):
                    invited.add(nm)
                    st.setdefault("invited", []).append(nm)
                    n += 1
                    log("invited %s" % nm)
                    save_state(st)
                    time.sleep(3)
                else:
                    # a refusal is a manage too, and a rate limit is a
                    # signal to stop for the window rather than to try
                    # again immediately
                    msg = ""
                    code = ""
                    if isinstance(r2, dict):
                        det = r2.get("detail")
                        if isinstance(det, dict):
                            msg = det.get("message") or ""
                            code = det.get("code") or ""
                        else:
                            msg = json.dumps(det or r2)[:110]
                    if code == "RATE_LIMIT_ORG_MANAGE" or s2 == 429:
                        log("the window is full: %s" % msg[:130])
                        save_state(st)
                        return
                    failed.add(nm)
                    st.setdefault("failed", []).append(nm)
                    log("the invitation to %s was refused: %s" % (nm, msg[:110]))
                    time.sleep(1)
            offset += len(items)
            time.sleep(1)

    save_state(st)
    log("the cycle invited %d, the total invited: %d, the window used: %d"
        % (n, len(st.get("invited", [])), len(used)))


if __name__ == "__main__":
    main()
