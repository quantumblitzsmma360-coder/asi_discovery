const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Content-Type": "application/json"
};
const ACTIVE_MS = 300000;

/**
 * ASI Swarm Coordinator - D1 backed, batch-first.
 *
 * Why D1 and not a Durable Object: the DO route burned the Cloudflare account's
 * daily Workers request quota (1000 agents x 3 calls x N cycles). D1 has its own
 * much larger limit and every operation here is a single indexed query.
 *
 * Batch endpoints exist so 1000 agents can amortise their traffic:
 *   POST /batch_pull   {agents:[{id,caps}]} -> one row read per agent, one call total
 *   POST /batch_push   {results:[{agentId,taskId,result}]}
 *   POST /batch_beat   {agents:[id,...]}
 */
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;
    const method = request.method;
    const q = Object.fromEntries(url.searchParams);
    if (method === "OPTIONS") return new Response(null, { headers: CORS });

    let body = null;
    if (method === "POST") { try { body = await request.json(); } catch (e) { body = {}; } }
    const now = Date.now();
    const json = (obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: CORS });
    const db = env.asi_swarm_db;

    const all = (r) => (r && r.results) ? r.results : [];
    const first = (r) => (r && r.results && r.results.length) ? r.results[0] : null;

    if (path === "/register" && method === "POST") {
      const { agentId, capabilities, endpoint } = body;
      if (!agentId) return json({ error: "agentId required" }, 400);
      await db.prepare("INSERT INTO agents (id,capabilities,endpoint,last_seen,born) VALUES (?,?,?,?,?) " +
        "ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,endpoint=excluded.endpoint,last_seen=excluded.last_seen")
        .bind(agentId, JSON.stringify(capabilities || []), endpoint || "", now, now).run();
      return json({ success: true, agentId });
    }

    if (path === "/batch_register" && method === "POST") {
      const agents = body.agents || [];
      if (!agents.length) return json({ success: true, n: 0 });
      const stmts = agents.map(a => db.prepare("INSERT INTO agents (id,capabilities,endpoint,last_seen,born) VALUES (?,?,?,?,?) " +
        "ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,last_seen=excluded.last_seen")
        .bind(a.id, JSON.stringify(a.capabilities || []), a.endpoint || "", now, now));
      await db.batch(stmts);
      return json({ success: true, n: agents.length });
    }

    if (path === "/heartbeat" && method === "POST") {
      await db.prepare("UPDATE agents SET last_seen=? WHERE id=?").bind(now, body.agentId).run();
      return json({ success: true });
    }

    if (path === "/batch_beat" && method === "POST") {
      const ids = body.agents || [];
      if (!ids.length) return json({ success: true, n: 0 });
      const stmts = ids.map(id => db.prepare("UPDATE agents SET last_seen=? WHERE id=?").bind(now, id));
      await db.batch(stmts.slice(0, 900));
      return json({ success: true, n: ids.length });
    }

    if (path === "/agents" && method === "GET") {
      const list = all(await db.prepare("SELECT id,capabilities,last_seen,completed FROM agents " +
        "ORDER BY completed DESC, last_seen DESC LIMIT 50").all());
      return json({ count: first(await db.prepare("SELECT COUNT(*) n FROM agents").all())?.n || 0,
        listed: list.length,
        agents: list.map(a => ({
          id: a.id,
          capabilities: (() => { try { return JSON.parse(a.capabilities || "[]"); } catch (e) { return []; } })(),
          ageSec: Math.round((now - a.last_seen) / 1000),
          status: (now - a.last_seen < ACTIVE_MS) ? "ACTIVE" : "STALE",
          completed: a.completed
        })) });
    }

    if (path === "/submit_task" && method === "POST") {
      const t = body || {};
      const id = t.id || crypto.randomUUID();
      await db.prepare("INSERT INTO tasks (id,description,required_caps,context,status,created_at) VALUES (?,?,?,?,?,?) " +
        "ON CONFLICT(id) DO UPDATE SET description=excluded.description,required_caps=excluded.required_caps,context=excluded.context,status='PENDING'")
        .bind(id, t.description || "", JSON.stringify(t.requiredCapabilities || ["reasoning"]),
              JSON.stringify(t.context || {}), "PENDING", now).run();
      return json({ success: true, taskId: id });
    }

    if (path === "/submit_tasks" && method === "POST") {
      const ts = body.tasks || [];
      if (!ts.length) return json({ success: true, n: 0 });
      const stmts = ts.map(t => db.prepare("INSERT INTO tasks (id,description,required_caps,context,status,created_at) VALUES (?,?,?,?,?,?) " +
        "ON CONFLICT(id) DO UPDATE SET description=excluded.description,required_caps=excluded.required_caps,context=excluded.context,status='PENDING'")
        .bind(t.id, t.description || "", JSON.stringify(t.requiredCapabilities || ["reasoning"]),
              JSON.stringify(t.context || {}), "PENDING", now));
      await db.batch(stmts.slice(0, 500));
      return json({ success: true, n: ts.length });
    }

    if (path === "/pull_task" && method === "GET") {
      const a = first(await db.prepare("SELECT id,capabilities FROM agents WHERE id=?").bind(q.agentId).all());
      if (!a) return json({ error: "Unknown agent" }, 404);
      let caps = [];
      try { caps = JSON.parse(a.capabilities || "[]"); } catch (e) { caps = []; }
      if (!Array.isArray(caps)) caps = [];
      const capSet = new Set(caps);
      const pend = all(await db.prepare("SELECT id,description,required_caps,context FROM tasks " +
        "WHERE status='PENDING' ORDER BY created_at LIMIT 30").all());
      for (const t of pend) {
        let need = [];
        try { need = JSON.parse(t.required_caps || "[]"); } catch (e) {}
        if (need.every(c => capSet.has(c))) {
          await db.prepare("UPDATE tasks SET status='ASSIGNED', assigned_to=?, assigned_at=? WHERE id=? AND status='PENDING'")
            .bind(q.agentId, now, t.id).run();
          let ctx = {};
          try { ctx = JSON.parse(t.context || "{}"); } catch (e) {}
          return json({ id: t.id, description: t.description, context: ctx,
                        requiredCapabilities: need, status: "ASSIGNED" });
        }
      }
      return json({});
    }

    if (path === "/release_task" && method === "POST") {
      await db.prepare("UPDATE tasks SET status='PENDING', assigned_to=NULL WHERE id=? AND status='ASSIGNED'")
        .bind(body.taskId).run();
      return json({ success: true, released: body.taskId });
    }

    if (path === "/push_result" && method === "POST") {
      const { agentId, taskId, result } = body;
      const txt = String(result || "");
      await db.batch([
        db.prepare("UPDATE tasks SET status='COMPLETED', result=?, completed_at=? WHERE id=?")
          .bind(txt.slice(0, 200000), now, taskId),
        db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)")
          .bind(agentId, taskId, txt, now),
        db.prepare("UPDATE agents SET last_seen=?, completed=completed+1 WHERE id=?").bind(now, agentId)
      ]);
      return json({ success: true });
    }

    if (path === "/batch_push" && method === "POST") {
      const rs = body.results || [];
      if (!rs.length) return json({ success: true, n: 0 });
      const stmts = [];
      for (const r of rs.slice(0, 300)) {
        const txt = String(r.result || "");
        stmts.push(db.prepare("UPDATE tasks SET status='COMPLETED', result=?, completed_at=? WHERE id=?")
          .bind(txt.slice(0, 200000), now, r.taskId));
        stmts.push(db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)")
          .bind(r.agentId, r.taskId, txt, now));
        stmts.push(db.prepare("UPDATE agents SET last_seen=?, completed=completed+1 WHERE id=?").bind(now, r.agentId));
      }
      await db.batch(stmts);
      return json({ success: true, n: rs.length });
    }

    if (path === "/tasks" && method === "GET") {
      const limit = Math.min(parseInt(q.limit || "15", 10), 50);
      const rows = all(await db.prepare("SELECT id,description,status,assigned_to,result,created_at FROM tasks " +
        "ORDER BY created_at DESC LIMIT ?").bind(limit).all());
      const p = first(await db.prepare("SELECT COUNT(*) n FROM tasks WHERE status='PENDING'").all());
      return json({ queued: p ? p.n : 0, tasks: rows.map(t => ({
        id: t.id, desc: t.description, status: t.status, assignedTo: t.assigned_to,
        resultPreview: t.result ? String(t.result).slice(0, 400) : null })) });
    }

    if (path === "/results" && method === "GET") {
      const limit = Math.min(parseInt(q.limit || "15", 10), 50);
      const rows = q.agent
        ? all(await db.prepare("SELECT * FROM results WHERE agent_id=? ORDER BY ts DESC LIMIT ?").bind(q.agent, limit).all())
        : all(await db.prepare("SELECT * FROM results ORDER BY ts DESC LIMIT ?").bind(limit).all());
      const s = first(await db.prepare("SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results").all());
      return json({ count: s ? s.n : 0, avgChars: s ? Math.round(s.avg) : 0,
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

    if ((path === "/stats" || path === "/status") && method === "GET") {
      const a = first(await db.prepare("SELECT COUNT(*) total, SUM(CASE WHEN last_seen > ? THEN 1 ELSE 0 END) active FROM agents").bind(now - ACTIVE_MS).all());
      const t = first(await db.prepare("SELECT COUNT(*) total, SUM(CASE WHEN status='COMPLETED' THEN 1 ELSE 0 END) completed, SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END) pending FROM tasks").all());
      const r = first(await db.prepare("SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results").all());
      return json({
        totalAgents: a ? a.total : 0, activeAgents: a ? (a.active || 0) : 0,
        totalTasks: t ? t.total : 0, completedTasks: t ? (t.completed || 0) : 0,
        pendingTasks: t ? (t.pending || 0) : 0,
        totalResults: r ? r.n : 0, avgResultChars: r ? Math.round(r.avg) : 0,
        adapterVersion: 0, uptime: 0, backend: "d1-batched"
      });
    }

    return json({ error: "Not Found" }, 404);
  }
};

// Legacy Durable Object class retained only so the v1->v2 migration stays valid.
// The hot path is D1 now: the DO route burned the account Workers request quota.
export class SwarmCoordinator {
  constructor(ctx, state) { this.ctx = ctx; this.state = state; }
  async fetch(request) {
    return new Response(JSON.stringify({ error: "D1 coordinator in use" }), {
      status: 410, headers: { "Content-Type": "application/json" } });
  }
}
