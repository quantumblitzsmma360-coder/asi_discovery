"""ASI Swarm D1-direct coordinator: talks to Cloudflare D1 without the Worker hot path.

Why: 1000 agents x 3 Worker calls per cycle exhausted the Cloudflare account's
daily Workers request quota (account-wide HTTP 429 / error 1027). D1 has its own,
much larger limit and is reachable directly through the D1 REST API.

This module keeps a local SQLite mirror of the swarm state, and a single
synchroniser process pushes/pulls to D1 in BATCHES. Agents talk only to the
local process over localhost, so their traffic never touches the Workers quota.

Architecture:
    agents (1000 threads)
        -> localhost:8790  (this server, in-memory + local sqlite)
        -> batched D1 sync every N seconds (one API call per batch)
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, sqlite3, threading, time, urllib.request, urllib.error, hashlib, random

COORD = os.getenv("SWARM_COORDINATOR", "https://asi-swarm-coordinator.23m229.workers.dev")
D1_DB = os.getenv("D1_DB", "C:/Users/Kashy/asi_discovery/.agent/swarm_local.db")
D1_ACCOUNT = os.getenv("CF_ACCOUNT", "e03fe00f3e766275123da3a5abf259a4")
D1_ID = os.getenv("D1_ID", "00de42b4-e29a-4e12-89d8-47f9f3fce28b")
# The Cloudflare credential comes from the wrangler OAuth session, which is
# refreshed when it expires. The old static token in .agent/cf_token.txt
# was dead and every sync was refused with a 401.
try:
    import cf_credential
    CF_TOKEN = cf_credential.token()
except Exception:
    CF_TOKEN = os.getenv("CF_API_TOKEN", "")
SYNC_EVERY = int(os.getenv("SYNC_EVERY", "20"))
ACTIVE_MS = 300000
CAPS = ["reasoning", "coding", "math", "research", "verification"]
PORT = int(os.getenv("SWARM_LOCAL_PORT", "8790"))

_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_stop = threading.Event()
_lock = threading.RLock()


# The d1 breaker. The cloudflare token expired, so every sync attempt was
# refused with a 401 and the loop retried every few seconds. Two hundred
# and forty of those failures in the log, and each one opened a socket,
# which is what exhausted the socket table and broke the other tiers.
# So a refusal opens the breaker and the sync sleeps for a long time
# before it tries again.
_d1_until = [0.0]
_d1_why = [""]


def d1(sql, params=None):
    """Run one D1 query via the REST API. Returns (ok, rows)."""
    if not CF_TOKEN:
        return (False, [])
    if time.time() < _d1_until[0]:
        return (False, [])
    url = ("https://api.cloudflare.com/client/v4/accounts/" + D1_ACCOUNT +
           "/d1/database/" + D1_ID + "/query")
    body = {"sql": sql, "params": params or []}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": "Bearer " + CF_TOKEN, "Content-Type": "application/json"})
    try:
        with _o.open(req, timeout=90) as r:
            j = json.loads(r.read() or b"{}")
        if not j.get("success"):
            errs = str(j.get("errors"))[:160]
            print("[sync] d1 rejected: " + errs, flush=True)
            _open_breaker(errs)
            return (False, [])
        out = []
        for res in (j.get("result") or []):
            out.extend(res.get("results") or [])
        return (True, out)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            # the token was refused, so a fresh one is fetched from wrangler
            # and the query is tried once more before the breaker opens
            try:
                import cf_credential
                fresh = cf_credential.token(force=True)
                if fresh and fresh != CF_TOKEN:
                    req2 = urllib.request.Request(url, data=json.dumps(body).encode(),
                        method="POST",
                        headers={"Authorization": "Bearer " + fresh,
                                 "Content-Type": "application/json"})
                    with _o.open(req2, timeout=90) as r2:
                        j2 = json.loads(r2.read() or b"{}")
                    if j2.get("success"):
                        globals()["CF_TOKEN"] = fresh
                        out = []
                        for res in (j2.get("result") or []):
                            out.extend(res.get("results") or [])
                        return (True, out)
            except Exception:
                pass
        _open_breaker("HTTP %s" % e.code)
        return (False, [])
    except Exception as e:
        _open_breaker(type(e).__name__ + " " + str(e)[:70])
        return (False, [])


def _open_breaker(why):
    """The sync is refused for a long time, so it stops burning sockets."""
    if why != _d1_why[0]:
        print("[sync] the d1 breaker is open: %s" % why, flush=True)
    _d1_why[0] = why
    _d1_until[0] = time.time() + 1800


# ------------------------------------------------------------------ local state
class Store:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS agents(id TEXT PRIMARY KEY, caps TEXT, endpoint TEXT,
          last_seen INTEGER, born INTEGER, completed INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, description TEXT, required_caps TEXT,
          context TEXT, status TEXT, assigned_to TEXT, assigned_at INTEGER, created_at INTEGER,
          completed_at INTEGER, result TEXT);
        CREATE TABLE IF NOT EXISTS results(id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT,
          task_id TEXT, result TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS pending_push(task_id TEXT PRIMARY KEY, agent_id TEXT, result TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS pending_tasks(id TEXT PRIMARY KEY, description TEXT, required_caps TEXT,
          context TEXT, created_at INTEGER);
        CREATE TABLE IF NOT EXISTS pending_agents(id TEXT PRIMARY KEY, caps TEXT, endpoint TEXT, ts INTEGER);
        CREATE INDEX IF NOT EXISTS ix_task_status ON tasks(status, created_at);
        CREATE INDEX IF NOT EXISTS ix_res_ts ON results(ts);
        """)
        self.db.commit()
        # Shared brain version currently distributed to every agent.
        self.brain = {"version": 0, "model": "", "train_loss": None,
                      "rows": 0, "source": "", "updated": 0}
        try:
            self.db.execute("CREATE TABLE IF NOT EXISTS brain_meta (k TEXT PRIMARY KEY, v TEXT)")
            row = self.db.execute("SELECT v FROM brain_meta WHERE k='current'").fetchone()
            if row:
                self.brain.update(json.loads(row[0]))
            self.db.commit()
        except Exception:
            pass


S = None
# the cached counts of the hot tables: (the time they were taken, the pair)
_stats_cache = [(0.0, (0, 0))]


def count_work(agent_ids, n=1):
    # The work is credited to the agent without storing the body, because
    # the verifier tier produces thousands of certificates a second and the
    # body of each one would fill the disk in a day. The certificate lives
    # in the science record, which is the authoritative copy.
    now = int(time.time() * 1000)
    with _lock:
        S.db.executemany(
            "UPDATE agents SET completed=completed+?, last_seen=? WHERE id=?",
            [(n, now, a) for a in agent_ids])
        S.db.commit()


def register(agent_id, caps, endpoint=""):
    with _lock:
        S.db.execute("INSERT INTO agents(id,caps,endpoint,last_seen,born) VALUES(?,?,?,?,?) "
                     "ON CONFLICT(id) DO UPDATE SET caps=excluded.caps,last_seen=excluded.last_seen",
                     (agent_id, json.dumps(caps or []), endpoint, int(time.time() * 1000),
                      int(time.time() * 1000)))
        S.db.execute("INSERT INTO pending_agents(id,caps,endpoint,ts) VALUES(?,?,?,?) "
                     "ON CONFLICT(id) DO UPDATE SET ts=excluded.ts",
                     (agent_id, json.dumps(caps or []), endpoint, int(time.time() * 1000)))
        S.db.commit()


def beat(agent_ids):
    now = int(time.time() * 1000)
    with _lock:
        S.db.executemany("UPDATE agents SET last_seen=? WHERE id=?",
                         [(now, a) for a in agent_ids])
        S.db.commit()




def reclaim_stale(window_ms=300000):
    # Tasks claimed by an agent that has not been seen for the window go back
    # to the queue. Returns how many were reclaimed.
    now = int(time.time() * 1000)
    cutoff = now - window_ms
    with _lock:
        # Only the stale rows, and a small limit: the reclaim runs under
        # the global lock and must not hold it for long.
        rows = S.db.execute(
            "SELECT id FROM tasks WHERE status='ASSIGNED' AND assigned_at < ? LIMIT 500",
            (cutoff,)).fetchall()
        if not rows:
            return 0
        S.db.executemany(
            "UPDATE tasks SET status='PENDING', assigned_to=NULL, assigned_at=NULL WHERE id=?",
            [(r[0],) for r in rows])
        S.db.commit()
    return len(rows)


def pull(agent_id):
    now = int(time.time() * 1000)
    with _lock:
        row = S.db.execute("SELECT caps FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not row:
            return {}
        try:
            caps = set(json.loads(row[0] or "[]"))
        except Exception:
            caps = set()
        rows = S.db.execute("SELECT id,description,required_caps,context FROM tasks "
                            "WHERE status='PENDING' ORDER BY created_at LIMIT 40").fetchall()
        for tid, desc, need, ctx in rows:
            try:
                needl = json.loads(need or "[]")
            except Exception:
                needl = []
            if all(c in caps for c in needl):
                S.db.execute("UPDATE tasks SET status='ASSIGNED', assigned_to=?, assigned_at=? WHERE id=?",
                             (agent_id, now, tid))
                S.db.commit()
                try:
                    ctxd = json.loads(ctx or "{}")
                except Exception:
                    ctxd = {}
                return {"id": tid, "description": desc, "context": ctxd,
                        "requiredCapabilities": needl, "status": "ASSIGNED"}
        return {}


def push(agent_id, task_id, result):
    now = int(time.time() * 1000)
    with _lock:
        S.db.execute("UPDATE tasks SET status='COMPLETED', result=?, completed_at=? WHERE id=?",
                     (str(result)[:200000], now, task_id))
        S.db.execute("INSERT INTO results(agent_id,task_id,result,ts) VALUES(?,?,?,?)",
                     (agent_id, task_id, str(result), now))
        S.db.execute("INSERT INTO pending_push(task_id,agent_id,result,ts) VALUES(?,?,?,?) "
                     "ON CONFLICT(task_id) DO UPDATE SET result=excluded.result,ts=excluded.ts",
                     (task_id, agent_id, str(result), now))
        S.db.execute("UPDATE agents SET last_seen=?, completed=completed+1 WHERE id=?",
                     (now, agent_id))
        S.db.commit()


def release(task_id):
    with _lock:
        S.db.execute("UPDATE tasks SET status='PENDING', assigned_to=NULL WHERE id=?", (task_id,))
        S.db.commit()


def submit(tasks):
    now = int(time.time() * 1000)
    with _lock:
        for t in tasks:
            S.db.execute("INSERT INTO tasks(id,description,required_caps,context,status,created_at) "
                         "VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET description=excluded.description,"
                         "required_caps=excluded.required_caps,context=excluded.context,status='PENDING'",
                         (t["id"], t.get("description", ""),
                          json.dumps(t.get("requiredCapabilities") or ["reasoning"]),
                          json.dumps(t.get("context") or {}), "PENDING", now))
            S.db.execute("INSERT INTO pending_tasks(id,description,required_caps,context,created_at) "
                         "VALUES(?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                         (t["id"], t.get("description", ""),
                          json.dumps(t.get("requiredCapabilities") or ["reasoning"]),
                          json.dumps(t.get("context") or {}), now))
        S.db.commit()
    return len(tasks)


def brain_info():
    # The shared brain: which model version every agent is currently using.
    return dict(S.brain)


_RECLAIM_AT = [0.0]


def _reclaim_tick(force=False):
    # On a timer, not on the request path: the reclaim takes the global
    # lock, and running it per request made every request queue behind
    # it until the hub stopped answering.
    now = time.time()
    if not force and now - _RECLAIM_AT[0] < 20.0:
        return 0
    _RECLAIM_AT[0] = now
    try:
        n = reclaim_stale()
    except Exception:
        return 0
    return n


def stats():
    # The counts of the hot tables are cached for ten seconds. The
    # results table is two gigabytes, and counting it on every call
    # held the global lock for seconds, so every other request to the
    # hub queued behind it and the bridge saw an empty answer.
    now = int(time.time() * 1000)
    with _lock:
        a = S.db.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
        act = S.db.execute("SELECT COUNT(*) FROM agents WHERE last_seen > ?", (now - ACTIVE_MS,)).fetchone()[0]
        t = S.db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        pend = S.db.execute("SELECT COUNT(*) FROM tasks WHERE status='PENDING'").fetchone()[0]
        comp = S.db.execute("SELECT COUNT(*) FROM tasks WHERE status='COMPLETED'").fetchone()[0]
        cached = _stats_cache[0]
        fresh = (now - cached[0]) < 10000
        r = cached[1]
    if not fresh:
        # the count of the big table runs on its own connection and
        # outside the lock, so it never blocks the hub
        try:
            c2 = sqlite3.connect(D1_DB, timeout=30)
            rr = c2.execute("SELECT COUNT(*), COALESCE(AVG(LENGTH(result)),0) FROM results").fetchone()
            c2.close()
            r = (rr[0], rr[1])
            _stats_cache[0] = (now, r)
        except Exception:
            r = cached[1]
    return {"totalAgents": a, "activeAgents": act, "totalTasks": t,
            "pendingTasks": pend, "completedTasks": comp,
            "totalResults": r[0], "avgResultChars": int(r[1]),
            "backend": "local-sqlite+d1-batch-sync"}


# ------------------------------------------------------------------ D1 sync
def sync_once():
    """Push local deltas to D1 in batches. One API call per batch."""
    if not CF_TOKEN:
        return 0
    with _lock:
        pend_tasks = S.db.execute("SELECT id,description,required_caps,context,created_at "
                                  "FROM pending_tasks LIMIT 200").fetchall()
        pend_push = S.db.execute("SELECT task_id,agent_id,result,ts FROM pending_push LIMIT 100").fetchall()
    n = 0
    with _lock:
        pend_agents = S.db.execute("SELECT id,caps,endpoint,ts FROM pending_agents LIMIT 200").fetchall()
    if pend_agents:
        # D1 caps at ~60 SQL variables per statement -> 10 agent rows (5 vars each)
        synced = []
        for chunk_start in range(0, len(pend_agents), 10):
            chunk = pend_agents[chunk_start:chunk_start + 10]
            vals, params = [], []
            for aid, caps, ep, ts in chunk:
                vals.append("(?,?,?,?,?)")
                params += [aid, caps, ep, ts, ts]
            sql = ("INSERT INTO agents(id,capabilities,endpoint,last_seen,born) VALUES " +
                   ",".join(vals) +
                   " ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,"
                   "last_seen=excluded.last_seen")
            ok, _ = d1(sql, params)
            if ok:
                synced.extend(c[0] for c in chunk)
        if synced:
            with _lock:
                S.db.executemany("DELETE FROM pending_agents WHERE id=?", [(a,) for a in synced])
                S.db.commit()
            n += len(synced)
    if pend_tasks:
        synced = []
        for chunk_start in range(0, len(pend_tasks), 10):
            chunk = pend_tasks[chunk_start:chunk_start + 10]
            vals, params = [], []
            for tid, desc, need, ctx, created in chunk:
                vals.append("(?,?,?,?,?,?)")
                params += [tid, desc, need, ctx, "PENDING", created]
            sql = ("INSERT INTO tasks(id,description,required_caps,context,status,created_at) VALUES " +
                   ",".join(vals) +
                   " ON CONFLICT(id) DO UPDATE SET description=excluded.description,"
                   "required_caps=excluded.required_caps,context=excluded.context,status='PENDING'")
            ok, _rows = d1(sql, params)
            if ok:
                synced.extend(c[0] for c in chunk)
        if synced:
            with _lock:
                S.db.executemany("DELETE FROM pending_tasks WHERE id=?", [(t,) for t in synced])
                S.db.commit()
            n += len(synced)
    if pend_push:
        # One batched insert for the results, instead of three round
        # trips per result. The old path spent fifty six seconds on
        # four hundred rows because every row made three calls to the
        # edge, so the queues grew faster than they drained.
        rows = pend_push[:400]
        synced = []
        for chunk_start in range(0, len(rows), 10):
            chunk = rows[chunk_start:chunk_start + 10]
            vals, params = [], []
            for tid, aid, res, ts in chunk:
                vals.append("(?,?,?,?)")
                params += [aid, tid, str(res)[:200000], ts]
            sql = "INSERT INTO results(agent_id,task_id,result,ts) VALUES " + ",".join(vals)
            ok, _ = d1(sql, params)
            if ok:
                synced.extend(c[0] for c in chunk)
        if synced:
            with _lock:
                S.db.executemany("DELETE FROM pending_push WHERE task_id=?", [(t,) for t in synced])
                S.db.commit()
            n += len(synced)
    return n


def sync_loop():
    while not _stop.is_set():
        try:
            n = sync_once()
            if n:
                print("[sync] pushed " + str(n) + " rows to D1", flush=True)
        except Exception as e:
            print("[sync] error " + type(e).__name__, flush=True)
        _stop.wait(SYNC_EVERY)


# ------------------------------------------------------------------ http server
def serve():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as HTTPServer
    import urllib.parse

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code, obj, ctype="application/json"):
            body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Length", str(len(body)))
            # One request, one response: a keep-alive connection held
            # by a hundred agents exhausts the worker pool.
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def close(self):
            # Close the connection after the response.
            try:
                super().close()
            except Exception:
                pass

        def do_OPTIONS(self):
            self._send(204, b"")

        def do_GET(self):
            _reclaim_tick()
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            aid = (q.get("agent_id") or q.get("agentId") or [""])[0]
            if u.path == "/brain":
                return self._send(200, brain_info())
            if u.path in ("/stats", "/status"):
                return self._send(200, stats())
            if u.path == "/pull_task":
                return self._send(200, pull(aid))
            if u.path == "/agents":
                with _lock:
                    rows = S.db.execute("SELECT id,caps,last_seen,completed FROM agents "
                                        "ORDER BY completed DESC LIMIT 100").fetchall()
                now = int(time.time() * 1000)
                return self._send(200, {"count": len(rows), "agents": [
                    {"id": r[0], "capabilities": json.loads(r[1] or "[]"),
                     "status": "ACTIVE" if now - r[2] < ACTIVE_MS else "STALE",
                     "completed": r[3]} for r in rows]})
            if u.path == "/results":
                with _lock:
                    rows = S.db.execute("SELECT agent_id,task_id,result,ts FROM results "
                                        "ORDER BY ts DESC LIMIT 20").fetchall()
                return self._send(200, {"results": [
                    {"agentId": r[0], "taskId": r[1], "result": r[2], "ts": r[3]} for r in rows]})
            if u.path == "/tasks":
                with _lock:
                    rows = S.db.execute("SELECT id,description,status,assigned_to FROM tasks "
                                        "ORDER BY created_at DESC LIMIT 20").fetchall()
                    qn = S.db.execute("SELECT COUNT(*) FROM tasks WHERE status='PENDING'").fetchone()[0]
                return self._send(200, {"queued": qn, "tasks": [
                    {"id": r[0], "desc": r[1], "status": r[2], "assignedTo": r[3]} for r in rows]})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            u = urllib.parse.urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            try:
                p = json.loads(raw or b"{}")
            except Exception:
                p = {}
            if u.path == "/count_work":
                count_work(p.get("agents") or [], int(p.get("n") or 1))
                return self._send(200, {"success": True})
            if u.path == "/register":
                register(p.get("agent_id") or p.get("agentId"), p.get("capabilities") or CAPS,
                         p.get("endpoint") or "")
                return self._send(200, {"success": True})
            if u.path == "/batch_register":
                for a in (p.get("agents") or []):
                    register(a.get("id"), a.get("capabilities") or CAPS, a.get("endpoint") or "")
                return self._send(200, {"success": True, "n": len(p.get("agents") or [])})
            if u.path == "/batch_beat":
                beat(p.get("agents") or [])
                return self._send(200, {"success": True})
            if u.path == "/heartbeat":
                beat([p.get("agent_id") or p.get("agentId")])
                return self._send(200, {"success": True})
            if u.path == "/submit_task":
                submit([p])
                return self._send(200, {"success": True, "taskId": p.get("id")})
            if u.path == "/submit_tasks":
                return self._send(200, {"success": True, "n": submit(p.get("tasks") or [])})
            if u.path == "/push_result":
                push(p.get("agent_id") or p.get("agentId"), p.get("task_id") or p.get("taskId"),
                     p.get("result") or "")
                return self._send(200, {"success": True})
            if u.path == "/batch_push":
                cnt = 0
                for r in (p.get("results") or []):
                    push(r.get("agent_id") or r.get("agentId"), r.get("task_id") or r.get("taskId"),
                         r.get("result") or "")
                    cnt += 1
                return self._send(200, {"success": True, "n": cnt})
            if u.path == "/release_task":
                release(p.get("task_id") or p.get("taskId"))
                return self._send(200, {"success": True})
            if u.path == "/set_brain_version":
                S.brain = {"version": p.get("version") or 0,
                           "model": p.get("model") or "",
                           "train_loss": p.get("train_loss"),
                           "rows": p.get("rows"),
                           "source": p.get("source") or "",
                           "updated": int(time.time())}
                with _lock:
                    S.db.execute("CREATE TABLE IF NOT EXISTS brain_meta (k TEXT PRIMARY KEY, v TEXT)")
                    S.db.execute("INSERT OR REPLACE INTO brain_meta(k,v) VALUES(?,?)",
                                 ("current", json.dumps(S.brain)))
                    S.db.commit()
                return self._send(200, {"success": True, "brain": S.brain})
            if u.path == "/brain":
                return self._send(200, brain_info())
            return self._send(404, {"error": "not found"})

    class Bounded(HTTPServer):
        # A fixed number of worker threads: an unbounded server grew a
        # thread per connection and wedged under three hundred agents.
        daemon_threads = True
        request_queue_size = 128

        def process_request(self, request, client_address):
            _POOL.submit(_handle, self, request, client_address)

        def handle_error(self, request, client_address):
            pass

    def _handle(server, request, client_address):
        try:
            server.finish_request(request, client_address)
        except Exception:
            pass
        finally:
            try:
                server.shutdown_request(request)
            except Exception:
                pass

    from concurrent.futures import ThreadPoolExecutor
    _POOL = ThreadPoolExecutor(max_workers=int(os.getenv("HUB_WORKERS", "48")),
                             thread_name_prefix="hub")
    Bounded.allow_reuse_address = True
    # Bound on every interface: the bridge and the public tunnels need
    # to reach it, not only this box.
    Bounded(("0.0.0.0", PORT), H).serve_forever()


def main():
    global S
    S = Store(D1_DB)
    threading.Thread(target=serve, daemon=True).start()
    threading.Thread(target=sync_loop, daemon=True).start()
    print("[hub] up. local port=" + str(PORT) + " d1_sync=" + str(SYNC_EVERY) + "s", flush=True)
    while True:
        time.sleep(45)
        print("[hub] " + json.dumps(stats())[:220], flush=True)


if __name__ == "__main__":
    main()
