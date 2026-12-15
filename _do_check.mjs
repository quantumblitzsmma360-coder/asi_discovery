const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Content-Type": "application/json"
};
const ACTIVE_MS = 300000;
const MAX_RESULTS = 5000;

/**
 * Durable Object: in-memory hot state + Durable-Object SQLite for durability.
 * Avoids D1's 5M rows/day read ceiling entirely - hot reads never touch SQL.
 */
export class SwarmCoordinator {
  constructor(ctx, state) {
    this.ctx = ctx;
    this.state = state;
    this.loaded = false;
    this.agents = new Map();
    this.tasks = new Map();
    this.queue = [];
    this.results = [];
    this.counters = { agents: 0, results: 0, chars: 0, completed: 0, tasks: 0 };
    this.adapter = { path: null, version: 0 };
    this.memory = new Map();
    this.started = Date.now();
    this.persistInFlight = false;
  }

  async ensureLoaded() {
    if (this.loaded) return;
    this.loaded = true;
    try {
      const snap = await this.ctx.storage.get("snapshot");
      if (snap) {
        for (const a of snap.agents || []) this.agents.set(a.id, a);
        for (const t of snap.tasks || []) this.tasks.set(t.id, t);
        this.queue = snap.queue || [];
        this.results = snap.results || [];
        this.counters = snap.counters || this.counters;
        this.adapter = snap.adapter || this.adapter;
        for (const m of snap.memory || []) this.memory.set(m.k, m.v);
        this.started = snap.started || this.started;
      }
    } catch (e) {}
    // Durable SQL mirror for results history (write-through, read only on cold start)
    try {
      await this.ctx.storage.sql.exec(
        "CREATE TABLE IF NOT EXISTS result_log (" +
        "id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT, task_id TEXT, result TEXT, ts INTEGER)");
      const rows = await this.ctx.storage.sql.exec(
        "SELECT agent_id, task_id, result, ts FROM result_log ORDER BY id DESC LIMIT " + MAX_RESULTS);
      if (rows && rows.length && this.results.length === 0) {
        this.results = rows.slice().reverse().map(r => ({
          agentId: r.agent_id, taskId: r.task_id, result: r.result, ts: r.ts }));
      }
    } catch (e) {}
  }

  async persist() {
    if (this.persistInFlight) return;
    this.persistInFlight = true;
    try {
      await this.ctx.storage.put("snapshot", {
        agents: Array.from(this.agents.values()),
        tasks: Array.from(this.tasks.values()),
        queue: this.queue,
        results: this.results.slice(-1200),
        counters: this.counters,
        adapter: this.adapter,
        memory: Array.from(this.memory.entries()).map(([k, v]) => ({ k, v })),
        started: this.started
      });
    } catch (e) {}
    this.persistInFlight = false;
  }

  async handle(request) {
    await this.ensureLoaded();
    const url = new URL(request.url);
    const path = url.pathname;
    const method = request.method;
    const q = Object.fromEntries(url.searchParams);
    if (method === "OPTIONS") return new Response(null, { headers: CORS });

    let body = null;
    if (method === "POST") { try { body = await request.json(); } catch (e) { body = {}; } }
    const now = Date.now();
    const json = (obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: CORS });

    if (path === "/register" && method === "POST") {
      const { agentId, capabilities, endpoint } = body;
      if (!agentId) return json({ error: "agentId required" }, 400);
      const prev = this.agents.get(agentId);
      this.agents.set(agentId, {
        id: agentId,
        capabilities: capabilities || (prev && prev.capabilities) || [],
        endpoint: endpoint || (prev && prev.endpoint) || "",
        lastSeen: now, born: prev ? prev.born : now, completed: prev ? prev.completed : 0
      });
      if (!prev) this.counters.agents++;
      this.schedulePersist();
      return json({ success: true, agentId });
    }

    if (path === "/heartbeat" && method === "POST") {
      const a = this.agents.get(body.agentId);
      if (a) a.lastSeen = now;
      return json({ success: true });
    }

    if (path === "/agents" && method === "GET") {
      const list = Array.from(this.agents.values())
        .sort((x, y) => y.completed - x.completed)
        .slice(0, 50)
        .map(a => ({ id: a.id, capabilities: a.capabilities,
          ageSec: Math.round((now - a.lastSeen) / 1000),
          status: (now - a.lastSeen < ACTIVE_MS) ? "ACTIVE" : "STALE",
          completed: a.completed, endpoint: a.endpoint }));
      return json({ count: this.agents.size, listed: list.length, agents: list });
    }

    if (path === "/submit_task" && method === "POST") {
      const t = body || {};
      const id = t.id || crypto.randomUUID();
      const prev = this.tasks.get(id);
      this.tasks.set(id, {
        id, description: t.description || "",
        requiredCapabilities: t.requiredCapabilities || ["reasoning"],
        context: t.context || {}, status: "PENDING",
        createdAt: prev ? prev.createdAt : now, assignedTo: null
      });
      if (!prev) { this.queue.push(id); this.counters.tasks++; }
      else if (!this.queue.includes(id)) this.queue.push(id);
      this.schedulePersist();
      return json({ success: true, taskId: id });
    }

    if (path === "/pull_task" && method === "GET") {
      const a = this.agents.get(q.agentId);
      if (!a) return json({ error: "Unknown agent" }, 404);
      const caps = new Set(a.capabilities || []);
      for (let i = 0; i < this.queue.length; i++) {
        const id = this.queue[i];
        const t = this.tasks.get(id);
        if (!t || t.status !== "PENDING") { this.queue.splice(i, 1); i--; continue; }
        const need = t.requiredCapabilities || [];
        if (need.every(c => caps.has(c))) {
          this.queue.splice(i, 1);
          t.status = "ASSIGNED"; t.assignedTo = a.id; t.assignedAt = now;
          this.schedulePersist();
          return json({ id: t.id, description: t.description, context: t.context,
                        requiredCapabilities: need, status: "ASSIGNED" });
        }
      }
      return json({});
    }

    if (path === "/release_task" && method === "POST") {
      const t = this.tasks.get(body.taskId);
      if (t && t.status === "ASSIGNED") {
        t.status = "PENDING"; t.assignedTo = null;
        if (!this.queue.includes(t.id)) this.queue.unshift(t.id);
        this.schedulePersist();
        return json({ success: true, released: t.id });
      }
      return json({ success: false, reason: "not-assigned" });
    }

    if (path === "/push_result" && method === "POST") {
      const { agentId, taskId, result } = body;
      const t = this.tasks.get(taskId);
      if (t) { t.status = "COMPLETED"; t.result = String(result || "").slice(0, 200000); t.completedAt = now; }
      const entry = { agentId, taskId, result: String(result || ""), ts: now };
      this.results.push(entry);
      if (this.results.length > MAX_RESULTS) this.results.splice(0, this.results.length - MAX_RESULTS);
      const a = this.agents.get(agentId);
      if (a) { a.lastSeen = now; a.completed++; }
      this.counters.results++;
      this.counters.chars += entry.result.length;
      this.counters.completed++;
      try { this.ctx.storage.sql.exec(
        "INSERT INTO result_log (agent_id, task_id, result, ts) VALUES (?,?,?,?)",
        agentId, taskId, entry.result, now); } catch (e) {}
      this.schedulePersist();
      return json({ success: true });
    }

    if (path === "/tasks" && method === "GET") {
      const limit = Math.min(parseInt(q.limit || "15", 10), 50);
      const rows = Array.from(this.tasks.values())
        .sort((x, y) => (y.createdAt || 0) - (x.createdAt || 0))
        .slice(0, limit)
        .map(t => ({ id: t.id, desc: t.description, status: t.status,
          assignedTo: t.assignedTo || null,
          resultPreview: t.result ? String(t.result).slice(0, 400) : null }));
      return json({ queued: this.queue.length, total: this.tasks.size, tasks: rows });
    }

    if (path === "/results" && method === "GET") {
      const limit = Math.min(parseInt(q.limit || "15", 10), 50);
      let rows = q.agent
        ? this.results.filter(r => r.agentId === q.agent)
        : this.results.slice();
      rows = rows.sort((a, b) => b.ts - a.ts).slice(0, limit);
      const c = this.counters;
      return json({ count: c.results || 0,
        avgChars: c.results ? Math.round(c.chars / c.results) : 0,
        results: rows });
    }

    if (path === "/memory/write" && method === "POST") {
      this.memory.set(body.key, { value: body.value, expires: now + (body.ttl || 3600000) });
      this.schedulePersist();
      return json({ success: true });
    }
    if (path === "/memory/read" && method === "GET") {
      const e = this.memory.get(q.key);
      if (!e || e.expires < now) return json({});
      return json({ value: e.value });
    }

    if (path === "/latest_adapter" && method === "GET") return json(this.adapter);
    if (path === "/update_adapter" && method === "POST") {
      this.adapter = { path: body.path, version: body.version || 0 };
      this.schedulePersist();
      return json({ success: true });
    }

    if (path === "/broadcast" && method === "POST") {
      let n = 0;
      for (const a of Array.from(this.agents.values()).slice(0, 15)) {
        if (!a.endpoint) continue;
        n++;
        try { await fetch(a.endpoint + "/broadcast", { method: "POST",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }); } catch (e) {}
      }
      return json({ success: true, notified: n });
    }

    if ((path === "/stats" || path === "/status") && method === "GET") {
      let active = 0;
      for (const a of this.agents.values()) if (now - a.lastSeen < ACTIVE_MS) active++;
      const c = this.counters;
      const payload = {
        totalAgents: this.agents.size, activeAgents: active,
        totalTasks: this.tasks.size, completedTasks: c.completed || 0,
        pendingTasks: this.queue.length, totalResults: c.results || 0,
        avgResultChars: c.results ? Math.round(c.chars / c.results) : 0,
        adapterVersion: this.adapter.version || 0,
        uptime: Math.round((now - this.started) / 1000),
        backend: "durable-object-inmemory"
      };
      if (path === "/status") payload.pendingTasks = this.queue.length;
      return json(payload);
    }

    if (path === "/admin/persist" && (method === "POST" || method === "GET")) {
      await this.persist();
      return json({ success: true, agents: this.agents.size, tasks: this.tasks.size, results: this.results.length });
    }

    return json({ error: "Not Found" }, 404);
  }

  schedulePersist() {
    if (this._pt) return;
    this._pt = setTimeout(() => { this._pt = null; this.persist(); }, 15000);
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.headers.get("Upgrade") === "websocket") {
      return new Response("websocket not supported", { status: 400 });
    }
    if (url.pathname === "/__scheduled") {
      const id = env.COORDINATOR.idFromName("swarm");
      await env.COORDINATOR.get(id).fetch(new Request("https://do.local/admin/persist", { method: "POST" }));
      return new Response(JSON.stringify({ ok: true }), { headers: CORS });
    }
    const id = env.COORDINATOR.idFromName("swarm");
    return env.COORDINATOR.get(id).fetch(request);
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil((async () => {
      const id = env.COORDINATOR.idFromName("swarm");
      await env.COORDINATOR.get(id).fetch(new Request("https://do.local/admin/persist", { method: "POST" }));
    })());
  }
};
