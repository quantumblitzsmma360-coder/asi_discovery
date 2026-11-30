const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Content-Type": "application/json"
};
const ACTIVE_MS = 300000;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;
    const method = request.method;
    const db = env.asi_swarm_db;
    const q = Object.fromEntries(url.searchParams);
    if (method === "OPTIONS") return new Response(null, { headers: CORS });

    let body = null;
    if (method === "POST") { try { body = await request.json(); } catch (e) { body = {}; } }

    const now = Date.now();
    const json = (obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: CORS });
    const first = (r) => (r && r.results && r.results.length) ? r.results[0] : null;
    const all = (r) => (r && r.results) ? r.results : [];

    if (path === "/register" && method === "POST") {
      const { agentId, capabilities, endpoint } = body;
      if (!agentId) return json({ error: "agentId required" }, 400);
      await db.prepare("INSERT INTO agents (id,capabilities,endpoint,last_seen,born) VALUES (?,?,?,?,?) " +
        "ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,endpoint=excluded.endpoint,last_seen=excluded.last_seen")
        .bind(agentId, JSON.stringify(capabilities || []), endpoint || "", now, now).run();
      return json({ success: true, agentId });
    }

    if (path === "/heartbeat" && method === "POST") {
      const { agentId } = body;
      await db.prepare("UPDATE agents SET last_seen=? WHERE id=?").bind(now, agentId).run();
      return json({ success: true });
    }

    if (path === "/agents" && method === "GET") {
      const r = await db.prepare("SELECT a.id,a.capabilities,a.endpoint,a.last_seen,a.born," +
        "(SELECT COUNT(*) FROM results x WHERE x.agent_id=a.id) AS completed " +
        "FROM agents a ORDER BY completed DESC, last_seen DESC LIMIT 20").all();
      const agents = all(r).map(a => ({
        id: a.id,
        capabilities: (() => { try { return JSON.parse(a.capabilities || "[]"); } catch (e) { return []; } })(),
        ageSec: Math.round((now - a.last_seen) / 1000),
        status: (now - a.last_seen < ACTIVE_MS) ? "ACTIVE" : "STALE",
        completed: a.completed
      }));
      const c = first(await db.prepare("SELECT COUNT(*) n FROM agents").all());
      return json({ count: c ? c.n : 0, listed: agents.length, agents });
    }

    if (path === "/submit_task" && method === "POST") {
      const t = body || {}; const id = t.id || crypto.randomUUID();
      await db.prepare("INSERT INTO tasks (id,description,required_caps,context,status,created_at) VALUES (?,?,?,?,?,?) " +
        "ON CONFLICT(id) DO UPDATE SET description=excluded.description,required_caps=excluded.required_caps,context=excluded.context,status='PENDING'")
        .bind(id, t.description || "", JSON.stringify(t.requiredCapabilities || ["reasoning"]),
              JSON.stringify(t.context || {}), "PENDING", now).run();
      return json({ success: true, taskId: id });
    }

    if (path === "/pull_task" && method === "GET") {
      const agentId = q.agentId;
      const a = first(await db.prepare("SELECT id,capabilities,endpoint,last_seen,born FROM agents WHERE id=?").bind(agentId).all());
      if (!a) return json({ error: "Unknown agent" }, 404);
      let caps = [];
      try { caps = JSON.parse(a.capabilities || "[]"); } catch (e) { caps = []; }
      if (!Array.isArray(caps)) caps = [];
      const capSet = new Set(caps);
      const pend = all(await db.prepare("SELECT id,description,required_caps,context,status,created_at FROM tasks WHERE status='PENDING' ORDER BY created_at LIMIT 50").all());
      for (const t of pend) {
        let need = [];
        try { need = JSON.parse(t.required_caps || "[]"); } catch (e) {}
        if (need.every(c => capSet.has(c))) {
          let ctx = {};
          try { ctx = JSON.parse(t.context || "{}"); } catch (e) { ctx = {}; }
          await db.prepare("UPDATE tasks SET status='ASSIGNED', assigned_to=?, assigned_at=? WHERE id=? AND status='PENDING'")
            .bind(agentId, now, t.id).run();
          return json({ id: t.id, description: t.description, context: ctx,
                        requiredCapabilities: need, status: "ASSIGNED" });
        }
      }
      return json({});
    }

    if (path === "/push_result" && method === "POST") {
      const { agentId, taskId, result } = body;
      await db.prepare("UPDATE tasks SET status='COMPLETED', result=?, completed_at=? WHERE id=?")
        .bind(String(result || ""), now, taskId).run();
      await db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)")
        .bind(agentId, taskId, String(result || ""), now).run();
      await db.prepare("UPDATE agents SET last_seen=?, completed=completed+1 WHERE id=?").bind(now, agentId).run();
      return json({ success: true });
    }

    if (path === "/tasks" && method === "GET") {
      const limit = Math.min(parseInt(q.limit || "15", 10), 50);
      const rows = all(await db.prepare("SELECT id,description,status,assigned_to,result,created_at FROM tasks ORDER BY created_at DESC LIMIT ?").bind(limit).all());
      const tasks = rows.map(t => ({ id: t.id, desc: t.description, status: t.status,
        assignedTo: t.assigned_to, resultPreview: t.result ? String(t.result).slice(0, 400) : null }));
      const c = first(await db.prepare("SELECT COUNT(*) n FROM tasks WHERE status='PENDING'").all());
      return json({ queued: c ? c.n : 0, tasks });
    }

    if (path === "/release_task" && method === "POST") {
      const { taskId, agentId } = body;
      const t = first(await db.prepare("SELECT * FROM tasks WHERE id=?").bind(taskId).all());
      if (t && t.status === "ASSIGNED") {
        await db.prepare("UPDATE tasks SET status='PENDING', assigned_to=NULL WHERE id=?").bind(taskId).run();
        return json({ success: true, released: taskId, agentId: agentId || null });
      }
      return json({ success: false, reason: "not-assigned" });
    }

    if (path === "/results" && method === "GET") {
      const limit = Math.min(parseInt(q.limit || "15", 10), 50);
      const rows = q.agent
        ? all(await db.prepare("SELECT * FROM results WHERE agent_id=? ORDER BY ts DESC LIMIT ?").bind(q.agent, limit).all())
        : all(await db.prepare("SELECT * FROM results ORDER BY ts DESC LIMIT ?").bind(limit).all());
      const stats = first(await db.prepare("SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results").all());
      return json({ count: stats ? stats.n : 0, avgChars: stats ? Math.round(stats.avg) : 0,
        results: rows.map(r => ({ agentId: r.agent_id, taskId: r.task_id, result: r.result, ts: r.ts })) });
    }

    if (path === "/memory/write" && method === "POST") {
      await db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)")
        .bind("memory", "mem:" + body.key, JSON.stringify({ value: body.value, expires: now + (body.ttl || 3600000) }), now).run();
      return json({ success: true });
    }
    if (path === "/memory/read" && method === "GET") {
      const r = first(await db.prepare("SELECT result FROM results WHERE task_id=? ORDER BY ts DESC LIMIT 1").bind("mem:" + q.key).all());
      if (!r) return json({});
      try { const e = JSON.parse(r.result); if (e.expires < now) return json({}); return json({ value: e.value }); }
      catch (e) { return json({}); }
    }

    if (path === "/latest_adapter" && method === "GET") {
      const r = first(await db.prepare("SELECT result FROM results WHERE task_id='adapter' ORDER BY ts DESC LIMIT 1").all());
      let v = { path: null, version: 0 };
      if (r) { try { v = JSON.parse(r.result); } catch (e) {} }
      return json(v);
    }
    if (path === "/update_adapter" && method === "POST") {
      await db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)")
        .bind("adapter", "adapter", JSON.stringify({ path: body.path, version: body.version || 0 }), now).run();
      return json({ success: true });
    }

    if (path === "/broadcast" && method === "POST") {
      const rows = all(await db.prepare("SELECT endpoint FROM agents WHERE endpoint != '' LIMIT 15").all());
      let n = 0;
      for (const r of rows) {
        n++;
        try { await fetch(r.endpoint + "/broadcast", { method: "POST",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }); } catch (e) {}
      }
      return json({ success: true, notified: n });
    }

    if (path === "/stats" && method === "GET" || path === "/status" && method === "GET") {
      const a = first(await db.prepare("SELECT COUNT(*) total, SUM(CASE WHEN last_seen > ? THEN 1 ELSE 0 END) active FROM agents").bind(now - ACTIVE_MS).all());
      const t = first(await db.prepare("SELECT COUNT(*) total, SUM(CASE WHEN status='COMPLETED' THEN 1 ELSE 0 END) completed, SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END) pending FROM tasks").all());
      const r = first(await db.prepare("SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results").all());
      const ad = first(await db.prepare("SELECT result FROM results WHERE task_id='adapter' ORDER BY ts DESC LIMIT 1").all());
      let av = { path: null, version: 0 };
      if (ad) { try { av = JSON.parse(ad.result); } catch (e) {} }
      const mn = first(await db.prepare("SELECT MIN(born) b FROM agents").all());
      return json({
        totalAgents: a ? a.total : 0, activeAgents: a ? (a.active || 0) : 0,
        totalTasks: t ? t.total : 0, completedTasks: t ? (t.completed || 0) : 0,
        pendingTasks: t ? (t.pending || 0) : 0,
        totalResults: r ? r.n : 0,
        avgResultChars: r ? Math.round(r.avg) : 0,
        adapterVersion: av.version || 0,
        uptime: mn && mn.b ? Math.round((now - mn.b) / 1000) : 0
      });
    }

    return json({ error: "Not Found" }, 404);
  }
};
