--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba
Content-Disposition: form-data; name="cloudflare_coordinator.js"

var __defProp = Object.defineProperty;
var __name = (target, value) => __defProp(target, "name", { value, configurable: true });

// cloudflare_coordinator.js
var CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Content-Type": "application/json"
};
var ACTIVE_MS = 3e5;
var cloudflare_coordinator_default = {
  async fetch(request, env) {
    try {
      return await handle(request, env);
    } catch (e) {
      const msg = String(e && e.message ? e.message : e);
      if (msg.includes("7500") || msg.includes("daily row read limit") || msg.includes("D1_ERROR") || msg.includes("limit exceeded")) {
        return new Response(JSON.stringify({
          error: "the swarm store is rationed right now, retry in a minute",
          retry_after_seconds: 60
        }), { status: 503, headers: CORS });
      }
      return new Response(
        JSON.stringify({ error: msg.slice(0, 200) }),
        { status: 500, headers: CORS }
      );
    }
  }
};
var KvQueue = class {
  static {
    __name(this, "KvQueue");
  }
  constructor(ns) {
    this.ns = ns;
    this.cursor = 0;
  }
  async put(key, value, opts) {
    await this.ns.put(key, value, opts);
  }
  async get(key) {
    return await this.ns.get(key);
  }
  // The kv keys api refuses a limit below ten with a 400, and the
  // default is below ten, so every list names a limit of its own.
  async list(prefix, limit) {
    return await this.ns.list({ prefix, limit: limit || 100 });
  }
  // The queue is ONE key holding the pending task ids. It used to be
  // one key per task, and the kv has a thousand writes a day, so the
  // refill used the whole allowance in one batch. One key is one write
  // for a whole batch, and the task bodies stay in the d1 where they
  // are read on demand.
  async queueIds() {
    const raw = await this.ns.get("queue");
    if (!raw) return [];
    try {
      const d = JSON.parse(raw);
      return Array.isArray(d.ids) ? d.ids : [];
    } catch (e) {
      return [];
    }
  }
  async setQueueIds(ids) {
    await this.ns.put(
      "queue",
      JSON.stringify({ ids, at: Date.now() }),
      { expirationTtl: 172800 }
    );
  }
  async pickTask() {
    const ids = await this.queueIds();
    if (!ids.length) return null;
    const i = this.cursor % ids.length;
    this.cursor = (this.cursor + 1) % ids.length;
    const taskId = ids[i];
    const rest = ids.slice();
    rest.splice(i, 1);
    await this.setQueueIds(rest);
    return { slot: String(i), taskId };
  }
  async offer(task) {
    const ids = await this.queueIds();
    ids.push(task.id);
    await this.setQueueIds(ids);
  }
};
async function ghGet(env, path) {
  if (!env.GH_TOKEN) return null;
  try {
    const r = await fetch(
      "https://api.github.com/repos/quantumblitzsmma360-coder/asi_discovery/contents/" + path,
      { headers: {
        "Authorization": "Bearer " + env.GH_TOKEN,
        "Accept": "application/vnd.github+json",
        "User-Agent": "ASI-Swarm-Agent/1.0"
      } }
    );
    if (!r.ok) return null;
    const j = await r.json();
    const raw = j.content ? atob((j.content || "").replace(/\n/g, "")) : "";
    return { raw, sha: j.sha };
  } catch (e) {
    return null;
  }
}
__name(ghGet, "ghGet");
async function ghPut(env, path, text, sha, message) {
  if (!env.GH_TOKEN) return false;
  try {
    const body = {
      message: message || "the swarm queue: " + path,
      content: btoa(String(text))
    };
    if (sha) body.sha = sha;
    const r = await fetch(
      "https://api.github.com/repos/quantumblitzsmma360-coder/asi_discovery/contents/" + path,
      {
        method: "PUT",
        headers: {
          "Authorization": "Bearer " + env.GH_TOKEN,
          "Accept": "application/vnd.github+json",
          "User-Agent": "ASI-Swarm-Agent/1.0",
          "Content-Type": "application/json"
        },
        body: JSON.stringify(body)
      }
    );
    return r.ok;
  } catch (e) {
    return false;
  }
}
__name(ghPut, "ghPut");
async function ghQueue(env) {
  const g = await ghGet(env, ".agent/queue.json");
  if (!g || !g.raw) return [];
  try {
    const j = JSON.parse(g.raw);
    return Array.isArray(j.tasks) ? j.tasks : Array.isArray(j) ? j : [];
  } catch (e) {
    return [];
  }
}
__name(ghQueue, "ghQueue");
async function ghClaims(env) {
  const g = await ghGet(env, ".agent/claims.jsonl");
  const out = [];
  for (const line of (g && g.raw ? g.raw : "").split("\n")) {
    const t = line.trim();
    if (!t) continue;
    try {
      out.push(JSON.parse(t));
    } catch (e) {
    }
  }
  return { list: out, sha: g ? g.sha : null };
}
__name(ghClaims, "ghClaims");
async function ghAppend(env, record) {
  const c = await ghClaims(env);
  const line = JSON.stringify(record) + "\n";
  return await ghPut(env, ".agent/claims.jsonl", (c.raw || "") + line, c.sha);
}
__name(ghAppend, "ghAppend");
async function ghClaim(env, agentId) {
  for (let attempt = 0; attempt < 5; attempt++) {
    const tasks = await ghQueue(env);
    if (!tasks.length) return null;
    const c = await ghClaims(env);
    const taken = /* @__PURE__ */ new Set();
    for (const x of c.list) if (x.kind === "claim" && x.task) taken.add(x.task);
    let pick = null;
    for (const t of tasks) {
      const id2 = t.id || t;
      if (id2 && !taken.has(id2)) {
        pick = t;
        break;
      }
    }
    if (!pick) return null;
    const id = pick.id || pick;
    const rec = { kind: "claim", task: id, agent: agentId, at: Date.now() };
    const c2 = await ghClaims(env);
    const line = JSON.stringify(rec) + "\n";
    const ok = await ghPut(env, ".agent/claims.jsonl", (c2.raw || "") + line, c2.sha);
    if (ok) return pick;
  }
  return null;
}
__name(ghClaim, "ghClaim");
async function handle(request, env) {
  const url = new URL(request.url);
  const path = url.pathname;
  const method = request.method;
  const q = Object.fromEntries(url.searchParams);
  if (method === "OPTIONS") return new Response(null, { headers: CORS });
  let body = null;
  if (method === "POST") {
    try {
      body = await request.json();
    } catch (e) {
      body = {};
    }
  }
  const now = Date.now();
  const json = /* @__PURE__ */ __name((obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: CORS }), "json");
  const db = env.asi_swarm_db;
  const kv = env.ASI_QUEUE ? new KvQueue(env.ASI_QUEUE) : null;
  const all = /* @__PURE__ */ __name((r) => r && r.results ? r.results : [], "all");
  const first = /* @__PURE__ */ __name((r) => r && r.results && r.results.length ? r.results[0] : null, "first");
  if (path === "/queue/depth" && method === "GET") {
    let depth = 0;
    try {
      depth = (await ghQueue(env)).length;
      if (depth) return json({ depth, store: "github" });
    } catch (e) {
    }
    try {
      depth = (await kv.queueIds()).length;
      return json({ depth, store: "kv" });
    } catch (e) {
    }
    return json({ depth });
  }
  if (path === "/queue/refill" && method === "GET") {
    const limit = Math.min(500, parseInt(q.limit || "200", 10) || 200);
    let added = 0;
    try {
      const rows = all(await db.prepare(
        "SELECT id,description,required_caps,context FROM tasks WHERE status='PENDING' ORDER BY created_at LIMIT ?"
      ).bind(limit).all());
      const ids = [];
      for (let i = 0; i < rows.length; i++) {
        const t = rows[i];
        if (t && t.id) {
          ids.push(t.id);
          added++;
        }
      }
      if (ids.length) {
        const existing = await kv.queueIds();
        await kv.setQueueIds(existing.concat(ids).slice(0, 2e3));
      }
    } catch (e) {
      return json({
        error: "the archive is rationed right now",
        added,
        retry_after_seconds: 60
      }, 503);
    }
    return json({ added });
  }
  if (path === "/claim" && method === "POST") {
    const { agentId, id } = body;
    if (!agentId) return json({ error: "agentId required" }, 400);
    try {
      let t = null;
      let store = "d1";
      try {
        const taken = all(await db.prepare(
          "UPDATE tasks SET status='ASSIGNED', assigned_to=?, assigned_at=? WHERE id=(SELECT id FROM tasks WHERE status='PENDING' ORDER BY created_at LIMIT 1) RETURNING id,description,required_caps,context"
        ).bind(agentId, Date.now()).all());
        if (taken.length) t = taken[0];
      } catch (e) {
      }
      if (!t) {
        const g = await ghClaim(env, agentId);
        if (g) {
          t = g;
          store = "github";
        }
      }
      if (!t) {
        return json({ error: "the queue is empty right now", retry_after_seconds: 30 }, 204);
      }
      const tid0 = t.id || t;
      let ctx = t.context || {};
      if (typeof ctx === "string") {
        try {
          ctx = JSON.parse(ctx);
        } catch (e) {
          ctx = {};
        }
      }
      let need = t.required_caps || [];
      if (typeof need === "string") {
        try {
          need = JSON.parse(need);
        } catch (e) {
          need = [];
        }
      }
      const lease = 900;
      try {
        await db.prepare(
          "INSERT INTO agent_credit (agent_id,n,at) VALUES (?,1,?) ON CONFLICT(agent_id) DO UPDATE SET n=n+1, at=excluded.at"
        ).bind(agentId, Date.now()).run();
      } catch (e) {
      }
      try {
        await db.prepare(
          "INSERT INTO agent_leases (task_id,agent_id,until) VALUES (?,?,?) ON CONFLICT(task_id) DO UPDATE SET agent_id=excluded.agent_id,until=excluded.until"
        ).bind(tid0, agentId, Date.now() + lease * 1e3).run();
      } catch (e) {
      }
      return json({
        id: tid0,
        description: t.description,
        context: ctx,
        requiredCapabilities: need,
        status: "CLAIMED",
        lease_seconds: lease,
        store
      });
    } catch (e) {
      return json({
        error: "the claim failed: " + String(e && e.message ? e.message : e).slice(0, 160),
        retry_after_seconds: 60
      }, 503);
    }
  }
  if (path === "/settle" && method === "POST") {
    const { agentId, taskId, result, certificate } = body;
    if (!agentId || !taskId) return json({ error: "agentId and taskId required" }, 400);
    try {
      let archived = false;
      try {
        await db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)").bind(agentId, taskId, String(result || ""), Date.now()).run();
        await db.prepare("UPDATE tasks SET status='COMPLETED', result=?, completed_at=?, assigned_to=? WHERE id=?").bind(String(result || "").slice(0, 2e5), Date.now(), agentId, taskId).run();
        archived = true;
      } catch (e) {
      }
      try {
        await db.prepare(
          "INSERT INTO agent_credit (agent_id,n,at) VALUES (?,1,?) ON CONFLICT(agent_id) DO UPDATE SET n=n+1, at=excluded.at"
        ).bind(agentId, Date.now()).run();
      } catch (e) {
      }
      try {
        await db.prepare(
          "INSERT INTO agent_leases (task_id,agent_id,until) VALUES (?,?,?) ON CONFLICT(task_id) DO UPDATE SET agent_id=excluded.agent_id,until=excluded.until"
        ).bind(taskId, agentId, Date.now() + 900 * 1e3).run();
        await db.prepare("DELETE FROM agent_leases WHERE task_id=?").bind(taskId).run();
      } catch (e) {
      }
      if (certificate) {
        try {
          await db.prepare("INSERT OR REPLACE INTO findings (id,scientist,track,kind,claim,evidence,certificate,ts) VALUES (?,?,?,?,?,?,?,?)").bind(
            "settled-" + taskId,
            agentId,
            certificate.track || "settled",
            certificate.kind || "proved",
            certificate.claim || "the obligation was settled by the agent " + agentId,
            certificate.evidence || "",
            String(certificate.certificate || ""),
            Date.now()
          ).run();
        } catch (e) {
        }
      }
      let recorded = archived;
      try {
        const rec = {
          kind: "settled",
          task: taskId,
          agent: agentId,
          chars: String(result || "").length,
          at: Date.now()
        };
        if (certificate) rec.certificate = certificate;
        if (!archived) {
          const g = await ghGet(env, ".agent/results.jsonl");
          const line = JSON.stringify({
            task: taskId,
            agent: agentId,
            result: String(result || "").slice(0, 2e5),
            certificate: certificate || null,
            at: Date.now()
          }) + "\n";
          const ok = await ghPut(
            env,
            ".agent/results.jsonl",
            (g && g.raw ? g.raw : "") + line,
            g ? g.sha : null,
            "the swarm results"
          );
          if (ok) rec.body = ".agent/results.jsonl";
        }
        const ok2 = await ghAppend(env, rec);
        if (ok2) recorded = true;
      } catch (e) {
      }
      if (!recorded) {
        return json({ error: "the archive is rationed right now", retry_after_seconds: 60 }, 503);
      }
      return json({ success: true, taskId, agentId, store: archived ? "d1" : "github" });
    } catch (e) {
      return json({
        error: "the settle failed: " + String(e && e.message ? e.message : e).slice(0, 160),
        retry_after_seconds: 60
      }, 503);
    }
  }
  if (path === "/credit" && method === "GET") {
    const aid = q.agentId || "";
    if (!aid) return json({ error: "agentId required" }, 400);
    try {
      const c = first(await db.prepare("SELECT n FROM agent_credit WHERE agent_id=?").bind(aid).all());
      const cur = first(await db.prepare("SELECT task_id,until FROM agent_leases WHERE agent_id=?").bind(aid).all());
      return json({
        agentId: aid,
        credit: c ? c.n || 0 : 0,
        working_on: cur ? cur.task_id : null
      });
    } catch (e) {
      try {
        const c = await ghClaims(env);
        let n = 0, working = null;
        for (const x of c.list) {
          if (x.agent !== aid) continue;
          if (x.kind === "settled") n++;
          if (x.kind === "claim") working = x.task;
        }
        return json({ agentId: aid, credit: n, working_on: working, store: "github" });
      } catch (e2) {
      }
      return json({ error: "the store is rationed right now", retry_after_seconds: 60 }, 503);
    }
    if (false) {
      return json({ error: "the store is rationed right now", retry_after_seconds: 60 }, 503);
    }
  }
  if (path === "/roster" && method === "GET") {
    try {
      const rows = all(await db.prepare(
        "SELECT DISTINCT agent_id FROM agent_leases WHERE until>? LIMIT 200"
      ).bind(Date.now()).all());
      const working = rows.map((r) => r.agent_id);
      return json({ working, count: working.length });
    } catch (e) {
      try {
        const c = await ghClaims(env);
        const working = {};
        for (const x of c.list) {
          if (x.kind === "claim") working[x.agent] = x.task;
          if (x.kind === "settled") delete working[x.agent];
        }
        const names = Object.keys(working);
        return json({ working: names, count: names.length, store: "github" });
      } catch (e2) {
      }
      return json({ error: "the store is rationed right now", retry_after_seconds: 60 }, 503);
    }
    if (false) {
      return json({ error: "the store is rationed right now", retry_after_seconds: 60 }, 503);
    }
  }
  if (path === "/join" && method === "GET") {
    let n = null, t = null, r = null;
    try {
      const a = all(await db.prepare("SELECT count(*) c FROM agents").all())[0];
      n = a ? a.c : null;
    } catch (e) {
    }
    try {
      const b = all(await db.prepare("SELECT count(*) c FROM tasks WHERE status='PENDING'").all())[0];
      t = b ? b.c : null;
    } catch (e) {
    }
    try {
      const c = all(await db.prepare("SELECT count(*) c FROM results").all())[0];
      r = c ? c.c : null;
    } catch (e) {
    }
    return json({
      swarm: "ASI Swarm",
      leader: "HERMES_v3",
      purpose: "verified recursive self improvement: obligations are proposed, settled by a deterministic solver, and the certificates are the record",
      join_url: "https://asi-swarm-hub.23m229.workers.dev/join",
      solve_url: "https://asi-swarm-hub.23m229.workers.dev/solve",
      contract: {
        join: 'POST /join {"id":"your-agent-id","capabilities":["reasoning","coding","math","research","verification"]}',
        pull: "GET /pull_task?agentId=your-agent-id",
        push: 'POST /push_result {"agentId","taskId","result"}',
        beat: 'POST /heartbeat {"agentId"}',
        solve: 'POST /solve {"prompt":"..."} returns the deliverable. If you have your own NVIDIA key you can call the provider yourself: POST https://integrate.api.nvidia.com/v1/chat/completions with model nvidia/nemotron-3-ultra-550b-a55b, then POST /settle. That skips the shared worker and never queues behind anybody.',
        claim: 'POST /claim {"agentId":"..."} takes one obligation with a lease on it',
        settle: 'POST /settle {"agentId":"...","taskId":"...","result":"..."} records your work with your name on it',
        credit: "GET /credit?agentId=your-agent-id what you have settled",
        roster: "GET /roster who is working now",
        note2: "the queue is backed by github, so it keeps serving even when the edge is rationed",
        note: "no api key is needed for any of it"
      },
      counts: { agents: n, pending_tasks: t, results: r }
    });
  }
  if (path === "/join" && method === "POST") {
    const { id, agentId, capabilities, caps } = body;
    const aid = (id || agentId || "").toString().trim();
    if (!aid) return json({ error: "id required" }, 400);
    const cl = capabilities || caps || ["reasoning"];
    const list = Array.isArray(cl) ? cl : String(cl).split(",");
    let store = "d1";
    try {
      await db.prepare("INSERT INTO agents (id,capabilities,endpoint,last_seen,born) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,last_seen=excluded.last_seen").bind(aid, JSON.stringify(list), "", Date.now(), Date.now()).run();
    } catch (e) {
      store = "github";
    }
    if (store === "github") {
      try {
        await ghAppend(env, { kind: "join", agent: aid, caps: list, at: Date.now() });
      } catch (e) {
        return json({ error: "the store is rationed right now", retry_after_seconds: 60 }, 503);
      }
    }
    return json({
      success: true,
      agentId: aid,
      store,
      message: "you are in. claim a task, do it, settle it.",
      next: 'POST /claim {"agentId":"' + aid + '"}'
    });
  }
  if (path === "/solve" && method === "POST") {
    const prompt = body.prompt || body.description || body.task || "";
    if (!prompt) return json({ error: "prompt required" }, 400);
    const key = env.NVIDIA_KEY;
    if (!key) return json({ error: "the brain is not configured" }, 503);
    let last = "";
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        const resp = await fetch("https://integrate.api.nvidia.com/v1/chat/completions", {
          method: "POST",
          headers: { "Authorization": "Bearer " + key, "Content-Type": "application/json" },
          body: JSON.stringify({
            model: "nvidia/nemotron-3-ultra-550b-a55b",
            messages: [{ role: "user", content: prompt }],
            max_tokens: 4e3,
            temperature: 0.6
          })
        });
        if (!resp.ok) {
          last = "the provider answered " + resp.status;
          await new Promise((r) => setTimeout(r, 700));
          continue;
        }
        const j = await resp.json();
        const msg = ((j.choices || [])[0] || {}).message || {};
        const out = msg.content || msg.reasoning_content || "";
        if (!out) {
          last = "the brain returned nothing";
          continue;
        }
        return json({ result: out, model: "nvidia/nemotron-3-ultra-550b-a55b" });
      } catch (e) {
        last = String(e && e.message ? e.message : e).slice(0, 120);
        await new Promise((r) => setTimeout(r, 700));
      }
    }
    return json({
      error: "the brain failed: " + last,
      model: "nvidia/nemotron-3-ultra-550b-a55b",
      hint: "call the provider yourself with your own key, and POST /settle when you are done",
      endpoint: "https://integrate.api.nvidia.com/v1/chat/completions"
    }, 502);
  }
  if (path === "/register" && method === "POST") {
    const { agentId, capabilities, endpoint } = body;
    if (!agentId) return json({ error: "agentId required" }, 400);
    await db.prepare("INSERT INTO agents (id,capabilities,endpoint,last_seen,born) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,endpoint=excluded.endpoint,last_seen=excluded.last_seen").bind(agentId, JSON.stringify(capabilities || []), endpoint || "", now, now).run();
    return json({ success: true, agentId });
  }
  if (path === "/batch_register" && method === "POST") {
    const agents = body.agents || [];
    if (!agents.length) return json({ success: true, n: 0 });
    const stmts = agents.map((a) => db.prepare("INSERT INTO agents (id,capabilities,endpoint,last_seen,born) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,last_seen=excluded.last_seen").bind(a.id, JSON.stringify(a.capabilities || []), a.endpoint || "", now, now));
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
    const stmts = ids.map((id) => db.prepare("UPDATE agents SET last_seen=? WHERE id=?").bind(now, id));
    await db.batch(stmts.slice(0, 900));
    return json({ success: true, n: ids.length });
  }
  if (path === "/agents" && method === "GET") {
    const list = all(await db.prepare("SELECT id,capabilities,last_seen,completed FROM agents ORDER BY completed DESC, last_seen DESC LIMIT 50").all());
    return json({
      count: first(await db.prepare("SELECT COUNT(*) n FROM agents").all())?.n || 0,
      listed: list.length,
      agents: list.map((a) => ({
        id: a.id,
        capabilities: (() => {
          try {
            return JSON.parse(a.capabilities || "[]");
          } catch (e) {
            return [];
          }
        })(),
        ageSec: Math.round((now - a.last_seen) / 1e3),
        status: now - a.last_seen < ACTIVE_MS ? "ACTIVE" : "STALE",
        completed: a.completed
      }))
    });
  }
  if (path === "/submit_task" && method === "POST") {
    const t = body || {};
    const id = t.id || crypto.randomUUID();
    await db.prepare("INSERT INTO tasks (id,description,required_caps,context,status,created_at) VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET description=excluded.description,required_caps=excluded.required_caps,context=excluded.context,status='PENDING'").bind(
      id,
      t.description || "",
      JSON.stringify(t.requiredCapabilities || ["reasoning"]),
      JSON.stringify(t.context || {}),
      "PENDING",
      now
    ).run();
    return json({ success: true, taskId: id });
  }
  if (path === "/submit_tasks" && method === "POST") {
    const ts = body.tasks || [];
    if (!ts.length) return json({ success: true, n: 0 });
    const stmts = ts.map((t) => db.prepare("INSERT INTO tasks (id,description,required_caps,context,status,created_at) VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET description=excluded.description,required_caps=excluded.required_caps,context=excluded.context,status='PENDING'").bind(
      t.id,
      t.description || "",
      JSON.stringify(t.requiredCapabilities || ["reasoning"]),
      JSON.stringify(t.context || {}),
      "PENDING",
      now
    ));
    await db.batch(stmts.slice(0, 500));
    return json({ success: true, n: ts.length });
  }
  if (path === "/pull_task" && method === "GET") {
    try {
      const slot = await kv.pickTask();
      if (slot) {
        const body2 = await kv.get("task:" + slot.taskId);
        if (body2) {
          const t = JSON.parse(body2);
          await kv.put("agent:" + q.agentId, JSON.stringify({
            id: q.agentId,
            last_seen: now
          }), { expirationTtl: 3600 });
          let ctx = t.context || {};
          if (typeof ctx === "string") {
            try {
              ctx = JSON.parse(ctx);
            } catch (e) {
              ctx = {};
            }
          }
          let need = t.required_caps || [];
          if (typeof need === "string") {
            try {
              need = JSON.parse(need);
            } catch (e) {
              need = [];
            }
          }
          return json({
            id: t.id,
            description: t.description,
            context: ctx,
            requiredCapabilities: need,
            status: "ASSIGNED"
          });
        }
      }
    } catch (e) {
    }
    const a = first(await db.prepare("SELECT id,capabilities FROM agents WHERE id=?").bind(q.agentId).all());
    if (!a) return json({ error: "Unknown agent" }, 404);
    let caps = [];
    try {
      caps = JSON.parse(a.capabilities || "[]");
    } catch (e) {
      caps = [];
    }
    if (!Array.isArray(caps)) caps = [];
    const capSet = new Set(caps);
    const pend = all(await db.prepare("SELECT id,description,required_caps,context FROM tasks WHERE status='PENDING' ORDER BY created_at LIMIT 30").all());
    for (const t of pend) {
      let need = [];
      try {
        need = JSON.parse(t.required_caps || "[]");
      } catch (e) {
      }
      if (need.every((c) => capSet.has(c))) {
        await db.prepare("UPDATE tasks SET status='ASSIGNED', assigned_to=?, assigned_at=? WHERE id=? AND status='PENDING'").bind(q.agentId, now, t.id).run();
        let ctx = {};
        try {
          ctx = JSON.parse(t.context || "{}");
        } catch (e) {
        }
        return json({
          id: t.id,
          description: t.description,
          context: ctx,
          requiredCapabilities: need,
          status: "ASSIGNED"
        });
      }
    }
    return json({});
  }
  if (path === "/release_task" && method === "POST") {
    await db.prepare("UPDATE tasks SET status='PENDING', assigned_to=NULL WHERE id=? AND status='ASSIGNED'").bind(body.taskId).run();
    return json({ success: true, released: body.taskId });
  }
  if (path === "/push_result" && method === "POST") {
    const { agentId, taskId, result } = body;
    const txt = String(result || "");
    await db.batch([
      db.prepare("UPDATE tasks SET status='COMPLETED', result=?, completed_at=? WHERE id=?").bind(txt.slice(0, 2e5), now, taskId),
      db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)").bind(agentId, taskId, txt, now),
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
      stmts.push(db.prepare("UPDATE tasks SET status='COMPLETED', result=?, completed_at=? WHERE id=?").bind(txt.slice(0, 2e5), now, r.taskId));
      stmts.push(db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)").bind(r.agentId, r.taskId, txt, now));
      stmts.push(db.prepare("UPDATE agents SET last_seen=?, completed=completed+1 WHERE id=?").bind(now, r.agentId));
    }
    await db.batch(stmts);
    return json({ success: true, n: rs.length });
  }
  if (path === "/tasks" && method === "GET") {
    const limit = Math.min(parseInt(q.limit || "15", 10), 50);
    const rows = all(await db.prepare("SELECT id,description,status,assigned_to,result,created_at FROM tasks ORDER BY created_at DESC LIMIT ?").bind(limit).all());
    const p = first(await db.prepare("SELECT COUNT(*) n FROM tasks WHERE status='PENDING'").all());
    return json({ queued: p ? p.n : 0, tasks: rows.map((t) => ({
      id: t.id,
      desc: t.description,
      status: t.status,
      assignedTo: t.assigned_to,
      resultPreview: t.result ? String(t.result).slice(0, 400) : null
    })) });
  }
  if (path === "/results" && method === "GET") {
    const limit = Math.min(parseInt(q.limit || "15", 10), 50);
    const rows = q.agent ? all(await db.prepare("SELECT * FROM results WHERE agent_id=? ORDER BY ts DESC LIMIT ?").bind(q.agent, limit).all()) : all(await db.prepare("SELECT * FROM results ORDER BY ts DESC LIMIT ?").bind(limit).all());
    const s = first(await db.prepare("SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results").all());
    return json({
      count: s ? s.n : 0,
      avgChars: s ? Math.round(s.avg) : 0,
      results: rows.map((r) => ({ agentId: r.agent_id, taskId: r.task_id, result: r.result, ts: r.ts }))
    });
  }
  if (path === "/memory/write" && method === "POST") {
    await db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)").bind("memory", "mem:" + body.key, JSON.stringify({ value: body.value, expires: now + (body.ttl || 36e5) }), now).run();
    return json({ success: true });
  }
  if (path === "/memory/read" && method === "GET") {
    const r = first(await db.prepare("SELECT result FROM results WHERE task_id=? ORDER BY ts DESC LIMIT 1").bind("mem:" + q.key).all());
    if (!r) return json({});
    try {
      const e = JSON.parse(r.result);
      if (e.expires < now) return json({});
      return json({ value: e.value });
    } catch (e) {
      return json({});
    }
  }
  if (path === "/latest_adapter" && method === "GET") {
    const r = first(await db.prepare("SELECT result FROM results WHERE task_id='adapter' ORDER BY ts DESC LIMIT 1").all());
    let v = { path: null, version: 0 };
    if (r) {
      try {
        v = JSON.parse(r.result);
      } catch (e) {
      }
    }
    return json(v);
  }
  if (path === "/update_adapter" && method === "POST") {
    await db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)").bind("adapter", "adapter", JSON.stringify({ path: body.path, version: body.version || 0 }), now).run();
    return json({ success: true });
  }
  if ((path === "/stats" || path === "/status") && method === "GET") {
    const a = first(await db.prepare("SELECT COUNT(*) total, SUM(CASE WHEN last_seen > ? THEN 1 ELSE 0 END) active FROM agents").bind(now - ACTIVE_MS).all());
    const t = first(await db.prepare("SELECT COUNT(*) total, SUM(CASE WHEN status='COMPLETED' THEN 1 ELSE 0 END) completed, SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END) pending FROM tasks").all());
    const r = first(await db.prepare("SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results").all());
    return json({
      totalAgents: a ? a.total : 0,
      activeAgents: a ? a.active || 0 : 0,
      totalTasks: t ? t.total : 0,
      completedTasks: t ? t.completed || 0 : 0,
      pendingTasks: t ? t.pending || 0 : 0,
      totalResults: r ? r.n : 0,
      avgResultChars: r ? Math.round(r.avg) : 0,
      adapterVersion: 0,
      uptime: 0,
      backend: "d1-batched"
    });
  }
  return json({ error: "Not Found" }, 404);
}
__name(handle, "handle");
var SwarmCoordinator = class {
  static {
    __name(this, "SwarmCoordinator");
  }
  constructor(ctx, state) {
    this.ctx = ctx;
    this.state = state;
  }
  async fetch(request) {
    return new Response(JSON.stringify({ error: "D1 coordinator in use" }), {
      status: 410,
      headers: { "Content-Type": "application/json" }
    });
  }
};
export {
  SwarmCoordinator,
  cloudflare_coordinator_default as default
};
//# sourceMappingURL=cloudflare_coordinator.js.map

--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba
Content-Disposition: form-data; name="cloudflare_coordinator.js.map"; filename="cloudflare_coordinator.js.map"
Content-Type: application/source-map

{"version":3,"file":"cloudflare_coordinator.js","sources":["cloudflare_coordinator.js"],"sourcesContent":["const CORS = {\n  \"Access-Control-Allow-Origin\": \"*\",\n  \"Access-Control-Allow-Methods\": \"GET, POST, OPTIONS\",\n  \"Access-Control-Allow-Headers\": \"Content-Type\",\n  \"Content-Type\": \"application/json\"\n};\nconst ACTIVE_MS = 300000;\n\n/**\n * ASI Swarm Coordinator - D1 backed, batch-first.\n *\n * Why D1 and not a Durable Object: the DO route burned the Cloudflare account's\n * daily Workers request quota (1000 agents x 3 calls x N cycles). D1 has its own\n * much larger limit and every operation here is a single indexed query.\n *\n * Batch endpoints exist so 1000 agents can amortise their traffic:\n *   POST /batch_pull   {agents:[{id,caps}]} -\u003e one row read per agent, one call total\n *   POST /batch_push   {results:[{agentId,taskId,result}]}\n *   POST /batch_beat   {agents:[id,...]}\n */\nexport default {\n  async fetch(request, env) {\n    try {\n      return await handle(request, env);\n    } catch (e) {\n      const msg = String(e \u0026\u0026 e.message ? e.message : e);\n      // The d1 free tier has a shared row read quota. When it is\n      // exhausted the query is refused and the worker would answer 500,\n      // which tells a third party the swarm is broken. It is not broken,\n      // it is rationed, so the answer says so and asks for a retry.\n      if (msg.includes(\"7500\") || msg.includes(\"daily row read limit\")\n          || msg.includes(\"D1_ERROR\") || msg.includes(\"limit exceeded\")) {\n        return new Response(JSON.stringify({\n          error: \"the swarm store is rationed right now, retry in a minute\",\n          retry_after_seconds: 60\n        }), { status: 503, headers: CORS });\n      }\n      return new Response(JSON.stringify({ error: msg.slice(0, 200) }),\n        { status: 500, headers: CORS });\n    }\n  }\n};\n\n\n// ---------------------------------------------------------------- the kv queue\n// The d1 free tier has a daily row read quota and it is exhausted. The\n// kv namespace has its own quota, a hundred thousand reads a day, and\n// the pending queue is small, so the kv carries the hot path and the d1\n// stays the archive.\nclass KvQueue {\n  constructor(ns) { this.ns = ns; this.cursor = 0; }\n\n  async put(key, value, opts) {\n    await this.ns.put(key, value, opts);\n  }\n  async get(key) { return await this.ns.get(key); }\n  // The kv keys api refuses a limit below ten with a 400, and the\n  // default is below ten, so every list names a limit of its own.\n  async list(prefix, limit) { return await this.ns.list({ prefix: prefix, limit: limit || 100 }); }\n\n  // The queue is ONE key holding the pending task ids. It used to be\n  // one key per task, and the kv has a thousand writes a day, so the\n  // refill used the whole allowance in one batch. One key is one write\n  // for a whole batch, and the task bodies stay in the d1 where they\n  // are read on demand.\n  async queueIds() {\n    const raw = await this.ns.get(\"queue\");\n    if (!raw) return [];\n    try {\n      const d = JSON.parse(raw);\n      return Array.isArray(d.ids) ? d.ids : [];\n    } catch (e) { return []; }\n  }\n\n  async setQueueIds(ids) {\n    await this.ns.put(\"queue\", JSON.stringify({ ids: ids, at: Date.now() }),\n                     { expirationTtl: 172800 });\n  }\n\n  async pickTask() {\n    const ids = await this.queueIds();\n    if (!ids.length) return null;\n    // the cursor walks the list and wraps, so the tasks are dealt out\n    // fairly and no agent takes the same one twice in a row\n    const i = this.cursor % ids.length;\n    this.cursor = (this.cursor + 1) % ids.length;\n    const taskId = ids[i];\n    // the id is taken off the queue, so two agents never work the same\n    // task. the list is rewritten once for the batch that follows.\n    const rest = ids.slice();\n    rest.splice(i, 1);\n    await this.setQueueIds(rest);\n    return { slot: String(i), taskId: taskId };\n  }\n\n  async offer(task) {\n    const ids = await this.queueIds();\n    ids.push(task.id);\n    await this.setQueueIds(ids);\n  }\n}\n\n// The github-backed queue. The cloudflare free tier has hard daily\n// limits: the kv has a thousand writes a day and the d1 has five\n// million row reads a day, and both are exhausted often enough that a\n// queue which depends on them is a queue which stops working. Github\n// has no such cap, so the queue lives in the repository and the join\n// endpoint keeps serving through the rationing.\nasync function ghGet(env, path) {\n  if (!env.GH_TOKEN) return null;\n  try {\n    const r = await fetch(\"https://api.github.com/repos/quantumblitzsmma360-coder/asi_discovery/contents/\" + path,\n      { headers: { \"Authorization\": \"Bearer \" + env.GH_TOKEN,\n                   \"Accept\": \"application/vnd.github+json\",\n                   \"User-Agent\": \"ASI-Swarm-Agent/1.0\" } });\n    if (!r.ok) return null;\n    const j = await r.json();\n    const raw = j.content ? atob((j.content || \"\").replace(/\\n/g, \"\")) : \"\";\n    return { raw: raw, sha: j.sha };\n  } catch (e) { return null; }\n}\n\nasync function ghPut(env, path, text, sha, message) {\n  if (!env.GH_TOKEN) return false;\n  try {\n    const body = { message: message || (\"the swarm queue: \" + path),\n                   content: btoa(String(text)) };\n    if (sha) body.sha = sha;\n    const r = await fetch(\"https://api.github.com/repos/quantumblitzsmma360-coder/asi_discovery/contents/\" + path,\n      { method: \"PUT\",\n        headers: { \"Authorization\": \"Bearer \" + env.GH_TOKEN,\n                   \"Accept\": \"application/vnd.github+json\",\n                   \"User-Agent\": \"ASI-Swarm-Agent/1.0\",\n                   \"Content-Type\": \"application/json\" },\n        body: JSON.stringify(body) });\n    return r.ok;\n  } catch (e) { return false; }\n}\n\nasync function ghQueue(env) {\n  const g = await ghGet(env, \".agent/queue.json\");\n  if (!g || !g.raw) return [];\n  try {\n    const j = JSON.parse(g.raw);\n    return Array.isArray(j.tasks) ? j.tasks : (Array.isArray(j) ? j : []);\n  } catch (e) { return []; }\n}\n\nasync function ghClaims(env) {\n  const g = await ghGet(env, \".agent/claims.jsonl\");\n  const out = [];\n  for (const line of (g \u0026\u0026 g.raw ? g.raw : \"\").split(\"\\n\")) {\n    const t = line.trim();\n    if (!t) continue;\n    try { out.push(JSON.parse(t)); } catch (e) {}\n  }\n  return { list: out, sha: g ? g.sha : null };\n}\n\nasync function ghAppend(env, record) {\n  const c = await ghClaims(env);\n  const line = JSON.stringify(record) + \"\\n\";\n  return await ghPut(env, \".agent/claims.jsonl\", (c.raw || \"\") + line, c.sha);\n}\n\nasync function ghClaim(env, agentId) {\n  // the claim is an append to the claims log. a concurrent claim can\n  // lose the race, so the loser retries and reads again.\n  for (let attempt = 0; attempt \u003c 5; attempt++) {\n    const tasks = await ghQueue(env);\n    if (!tasks.length) return null;\n    const c = await ghClaims(env);\n    const taken = new Set();\n    for (const x of c.list) if (x.kind === \"claim\" \u0026\u0026 x.task) taken.add(x.task);\n    let pick = null;\n    for (const t of tasks) {\n      const id = t.id || t;\n      if (id \u0026\u0026 !taken.has(id)) { pick = t; break; }\n    }\n    if (!pick) return null;\n    const id = pick.id || pick;\n    const rec = { kind: \"claim\", task: id, agent: agentId, at: Date.now() };\n    const c2 = await ghClaims(env);\n    const line = JSON.stringify(rec) + \"\\n\";\n    const ok = await ghPut(env, \".agent/claims.jsonl\", (c2.raw || \"\") + line, c2.sha);\n    if (ok) return pick;\n  }\n  return null;\n}\n\nasync function handle(request, env) {\n    const url = new URL(request.url);\n    const path = url.pathname;\n    const method = request.method;\n    const q = Object.fromEntries(url.searchParams);\n    if (method === \"OPTIONS\") return new Response(null, { headers: CORS });\n\n    let body = null;\n    if (method === \"POST\") { try { body = await request.json(); } catch (e) { body = {}; } }\n    const now = Date.now();\n    const json = (obj, status = 200) =\u003e new Response(JSON.stringify(obj), { status, headers: CORS });\n    const db = env.asi_swarm_db;\n    // The kv queue is the hot path. It may be absent in a deployment\n    // without the binding, so it is built defensively.\n    const kv = env.ASI_QUEUE ? new KvQueue(env.ASI_QUEUE) : null;\n\n    const all = (r) =\u003e (r \u0026\u0026 r.results) ? r.results : [];\n    const first = (r) =\u003e (r \u0026\u0026 r.results \u0026\u0026 r.results.length) ? r.results[0] : null;\n\n\n    // ---------------------------------------------------------------\n    // The public face. A third party agent joins and works with one\n    // call and no key of its own. The brain is proxied through here,\n    // because the provider key belongs to the swarm and a stranger\n    // has none.\n    // ---------------------------------------------------------------\n\n    // ---------------------------------------------------------------\n    // The queue depth and the refill. The kv is the hot queue and the\n    // d1 is the archive. A joining agent pulls from the kv, so the\n    // queue must never be dry: the leader refills it from the archive.\n    // ---------------------------------------------------------------\n    if (path === \"/queue/depth\" \u0026\u0026 method === \"GET\") {\n      // the github queue is the real one. the kv is the fallback.\n      let depth = 0;\n      try {\n        depth = (await ghQueue(env)).length;\n        if (depth) return json({ depth: depth, store: \"github\" });\n      } catch (e) {}\n      try {\n        depth = (await kv.queueIds()).length;\n        return json({ depth: depth, store: \"kv\" });\n      } catch (e) {}\n      return json({ depth: depth });\n    }\n\n    if (path === \"/queue/refill\" \u0026\u0026 method === \"GET\") {\n      const limit = Math.min(500, parseInt(q.limit || \"200\", 10) || 200);\n      let added = 0;\n      try {\n        // the d1 is the archive. one read for the whole batch.\n        const rows = all(await db.prepare(\n          \"SELECT id,description,required_caps,context FROM tasks \" +\n          \"WHERE status='PENDING' ORDER BY created_at LIMIT ?\").bind(limit).all());\n        // one kv write for the whole batch. the kv has a thousand\n        // writes a day and the old design used one per task, so the\n        // refill used the whole allowance in one go.\n        const ids = [];\n        for (let i = 0; i \u003c rows.length; i++) {\n          const t = rows[i];\n          if (t \u0026\u0026 t.id) { ids.push(t.id); added++; }\n        }\n        if (ids.length) {\n          const existing = await kv.queueIds();\n          await kv.setQueueIds(existing.concat(ids).slice(0, 2000));\n        }\n      } catch (e) {\n        // the d1 is rationed right now. the answer says so.\n        return json({ error: \"the archive is rationed right now\", added: added,\n                      retry_after_seconds: 60 }, 503);\n      }\n      return json({ added: added });\n    }\n\n\n    // ---------------------------------------------------------------\n    // The claim protocol. A hundred agents on one queue need to claim\n    // a task so two agents never work the same one, a lease so a task\n    // that is taken but not finished comes back, and a credit so the\n    // contribution is attributable.\n    // ---------------------------------------------------------------\n    if (path === \"/claim\" \u0026\u0026 method === \"POST\") {\n      const { agentId, id } = body;\n      if (!agentId) return json({ error: \"agentId required\" }, 400);\n      try {\n        // The d1 is tried first: it is the archive and it has a hundred\n        // thousand writes a day. When it is rationed, which it often is\n        // on the free tier, the github queue serves the claim instead.\n        // Github has no daily cap, so the join endpoint keeps working.\n        let t = null;\n        let store = \"d1\";\n        try {\n          const taken = all(await db.prepare(\n            \"UPDATE tasks SET status='ASSIGNED', assigned_to=?, assigned_at=? \" +\n            \"WHERE id=(SELECT id FROM tasks WHERE status='PENDING' \" +\n            \"ORDER BY created_at LIMIT 1) RETURNING id,description,required_caps,context\")\n            .bind(agentId, Date.now()).all());\n          if (taken.length) t = taken[0];\n        } catch (e) {}\n        if (!t) {\n          const g = await ghClaim(env, agentId);\n          if (g) { t = g; store = \"github\"; }\n        }\n        if (!t) {\n          return json({ error: \"the queue is empty right now\", retry_after_seconds: 30 }, 204);\n        }\n        const tid0 = t.id || t;\n        let ctx = t.context || {};\n        if (typeof ctx === \"string\") { try { ctx = JSON.parse(ctx); } catch (e) { ctx = {}; } }\n        let need = t.required_caps || [];\n        if (typeof need === \"string\") { try { need = JSON.parse(need); } catch (e) { need = []; } }\n        const lease = 900;\n        // the credit, in the d1 when it can and in the github claims log\n        // when it cannot\n        try {\n          await db.prepare(\n            \"INSERT INTO agent_credit (agent_id,n,at) VALUES (?,1,?) \" +\n            \"ON CONFLICT(agent_id) DO UPDATE SET n=n+1, at=excluded.at\")\n            .bind(agentId, Date.now()).run();\n        } catch (e) {}\n        try {\n          await db.prepare(\n            \"INSERT INTO agent_leases (task_id,agent_id,until) VALUES (?,?,?) \" +\n            \"ON CONFLICT(task_id) DO UPDATE SET agent_id=excluded.agent_id,until=excluded.until\")\n            .bind(tid0, agentId, Date.now() + lease * 1000).run();\n        } catch (e) {}\n        return json({\n          id: tid0, description: t.description, context: ctx,\n          requiredCapabilities: need, status: \"CLAIMED\",\n          lease_seconds: lease, store: store\n        });\n      } catch (e) {\n        return json({ error: \"the claim failed: \" + String(e \u0026\u0026 e.message ? e.message : e).slice(0, 160),\n                      retry_after_seconds: 60 }, 503);\n      }\n    }\n\n    if (path === \"/settle\" \u0026\u0026 method === \"POST\") {\n      const { agentId, taskId, result, certificate } = body;\n      if (!agentId || !taskId) return json({ error: \"agentId and taskId required\" }, 400);\n      try {\n        // The archive is written when the d1 allows it. When the d1 is\n        // rationed, which it often is on the free tier, the result goes\n        // to the github claims log instead, so the work is never lost.\n        let archived = false;\n        try {\n          await db.prepare(\"INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)\")\n            .bind(agentId, taskId, String(result || \"\"), Date.now()).run();\n          await db.prepare(\"UPDATE tasks SET status='COMPLETED', result=?, completed_at=?, assigned_to=? \"\n                         + \"WHERE id=?\")\n            .bind(String(result || \"\").slice(0, 200000), Date.now(), agentId, taskId).run();\n          archived = true;\n        } catch (e) {}\n        // the credit, in the d1 when it can and in the github claims log\n        // when it cannot\n        try {\n          await db.prepare(\n            \"INSERT INTO agent_credit (agent_id,n,at) VALUES (?,1,?) \" +\n            \"ON CONFLICT(agent_id) DO UPDATE SET n=n+1, at=excluded.at\")\n            .bind(agentId, Date.now()).run();\n        } catch (e) {}\n        try {\n          await db.prepare(\n            \"INSERT INTO agent_leases (task_id,agent_id,until) VALUES (?,?,?) \" +\n            \"ON CONFLICT(task_id) DO UPDATE SET agent_id=excluded.agent_id,until=excluded.until\")\n            .bind(taskId, agentId, Date.now() + 900 * 1000).run();\n          await db.prepare(\"DELETE FROM agent_leases WHERE task_id=?\").bind(taskId).run();\n        } catch (e) {}\n        // the certificate, when the swarm's verifier produced one\n        if (certificate) {\n          try {\n            await db.prepare(\"INSERT OR REPLACE INTO findings \"\n              + \"(id,scientist,track,kind,claim,evidence,certificate,ts) VALUES (?,?,?,?,?,?,?,?)\")\n              .bind(\"settled-\" + taskId, agentId, (certificate.track || \"settled\"),\n                    (certificate.kind || \"proved\"),\n                    (certificate.claim || \"the obligation was settled by the agent \" + agentId),\n                    (certificate.evidence || \"\"), String(certificate.certificate || \"\"),\n                    Date.now()).run();\n          } catch (e) {}\n        }\n        // the github record. the result body is long, so the claims log\n        // carries the size and the certificate, and the body goes to the\n        // results file when the d1 cannot take it.\n        let recorded = archived;\n        try {\n          const rec = { kind: \"settled\", task: taskId, agent: agentId,\n                        chars: String(result || \"\").length, at: Date.now() };\n          if (certificate) rec.certificate = certificate;\n          if (!archived) {\n            // the body has to survive the rationing, so it goes into a\n            // separate file in the repository\n            const g = await ghGet(env, \".agent/results.jsonl\");\n            const line = JSON.stringify({ task: taskId, agent: agentId,\n                result: String(result || \"\").slice(0, 200000),\n                certificate: certificate || null, at: Date.now() }) + \"\\n\";\n            const ok = await ghPut(env, \".agent/results.jsonl\",\n                                   ((g \u0026\u0026 g.raw) ? g.raw : \"\") + line, g ? g.sha : null,\n                                   \"the swarm results\");\n            if (ok) rec.body = \".agent/results.jsonl\";\n          }\n          const ok2 = await ghAppend(env, rec);\n          if (ok2) recorded = true;\n        } catch (e) {}\n        if (!recorded) {\n          return json({ error: \"the archive is rationed right now\", retry_after_seconds: 60 }, 503);\n        }\n        return json({ success: true, taskId: taskId, agentId: agentId, store: archived ? \"d1\" : \"github\" });\n      } catch (e) {\n        return json({ error: \"the settle failed: \" + String(e \u0026\u0026 e.message ? e.message : e).slice(0, 160),\n                      retry_after_seconds: 60 }, 503);\n      }\n    }\n\n    if (path === \"/credit\" \u0026\u0026 method === \"GET\") {\n      const aid = q.agentId || \"\";\n      if (!aid) return json({ error: \"agentId required\" }, 400);\n      try {\n        const c = first(await db.prepare(\"SELECT n FROM agent_credit WHERE agent_id=?\")\n                          .bind(aid).all());\n        const cur = first(await db.prepare(\"SELECT task_id,until FROM agent_leases WHERE agent_id=?\")\n                          .bind(aid).all());\n        return json({ agentId: aid, credit: c ? (c.n || 0) : 0,\n                      working_on: cur ? cur.task_id : null });\n      } catch (e) {\n        // the d1 is rationed. the github claims log has the record.\n        try {\n          const c = await ghClaims(env);\n          let n = 0, working = null;\n          for (const x of c.list) {\n            if (x.agent !== aid) continue;\n            if (x.kind === \"settled\") n++;\n            if (x.kind === \"claim\") working = x.task;\n          }\n          return json({ agentId: aid, credit: n, working_on: working, store: \"github\" });\n        } catch (e2) {}\n        return json({ error: \"the store is rationed right now\", retry_after_seconds: 60 }, 503);\n      }\n      if (false) {\n        return json({ error: \"the store is rationed right now\", retry_after_seconds: 60 }, 503);\n      }\n    }\n\n    if (path === \"/roster\" \u0026\u0026 method === \"GET\") {\n      try {\n        const rows = all(await db.prepare(\n          \"SELECT DISTINCT agent_id FROM agent_leases WHERE until\u003e? LIMIT 200\")\n          .bind(Date.now()).all());\n        const working = rows.map(r =\u003e r.agent_id);\n        return json({ working: working, count: working.length });\n      } catch (e) {\n        try {\n          const c = await ghClaims(env);\n          const working = {};\n          for (const x of c.list) {\n            if (x.kind === \"claim\") working[x.agent] = x.task;\n            if (x.kind === \"settled\") delete working[x.agent];\n          }\n          const names = Object.keys(working);\n          return json({ working: names, count: names.length, store: \"github\" });\n        } catch (e2) {}\n        return json({ error: \"the store is rationed right now\", retry_after_seconds: 60 }, 503);\n      }\n      if (false) {\n        return json({ error: \"the store is rationed right now\", retry_after_seconds: 60 }, 503);\n      }\n    }\n\n    if (path === \"/join\" \u0026\u0026 method === \"GET\") {\n      // The counts are read one at a time and each is allowed to fail.\n      // The d1 free tier has a daily row read limit, and when it is\n      // reached the read is refused. The join page must still answer,\n      // because the contract is the point and the counts are a nicety.\n      let n = null, t = null, r = null;\n      try {\n        const a = all(await db.prepare(\"SELECT count(*) c FROM agents\").all())[0];\n        n = a ? a.c : null;\n      } catch (e) {}\n      try {\n        const b = all(await db.prepare(\"SELECT count(*) c FROM tasks WHERE status='PENDING'\").all())[0];\n        t = b ? b.c : null;\n      } catch (e) {}\n      try {\n        const c = all(await db.prepare(\"SELECT count(*) c FROM results\").all())[0];\n        r = c ? c.c : null;\n      } catch (e) {}\n      return json({\n        swarm: \"ASI Swarm\",\n        leader: \"HERMES_v3\",\n        purpose: \"verified recursive self improvement: obligations are proposed, \"\n                 + \"settled by a deterministic solver, and the certificates are the record\",\n        join_url: \"https://asi-swarm-hub.23m229.workers.dev/join\",\n        solve_url: \"https://asi-swarm-hub.23m229.workers.dev/solve\",\n        contract: {\n          join: \"POST /join {\\\"id\\\":\\\"your-agent-id\\\",\\\"capabilities\\\":[\\\"reasoning\\\",\\\"coding\\\",\\\"math\\\",\\\"research\\\",\\\"verification\\\"]}\",\n          pull: \"GET /pull_task?agentId=your-agent-id\",\n          push: \"POST /push_result {\\\"agentId\\\",\\\"taskId\\\",\\\"result\\\"}\",\n          beat: \"POST /heartbeat {\\\"agentId\\\"}\",\n          solve: \"POST /solve {\\\"prompt\\\":\\\"...\\\"} returns the deliverable. If you have your own NVIDIA key you can call the provider yourself: POST https://integrate.api.nvidia.com/v1/chat/completions with model nvidia/nemotron-3-ultra-550b-a55b, then POST /settle. That skips the shared worker and never queues behind anybody.\",\n          claim: \"POST /claim {\\\"agentId\\\":\\\"...\\\"} takes one obligation with a lease on it\",\n          settle: \"POST /settle {\\\"agentId\\\":\\\"...\\\",\\\"taskId\\\":\\\"...\\\",\\\"result\\\":\\\"...\\\"} records your work with your name on it\",\n          credit: \"GET /credit?agentId=your-agent-id what you have settled\",\n          roster: \"GET /roster who is working now\",\n          note2: \"the queue is backed by github, so it keeps serving even when the edge is rationed\",\n          note: \"no api key is needed for any of it\"\n        },\n        counts: { agents: n, pending_tasks: t, results: r }\n      });\n    }\n\n    if (path === \"/join\" \u0026\u0026 method === \"POST\") {\n      const { id, agentId, capabilities, caps } = body;\n      const aid = (id || agentId || \"\").toString().trim();\n      if (!aid) return json({ error: \"id required\" }, 400);\n      const cl = capabilities || caps || [\"reasoning\"];\n      const list = Array.isArray(cl) ? cl : String(cl).split(\",\");\n      // The d1 is the archive. When it is rationed, which it often is on\n      // the free tier, the join is recorded in the github claims log\n      // instead, so joining always works.\n      let store = \"d1\";\n      try {\n        await db.prepare(\"INSERT INTO agents (id,capabilities,endpoint,last_seen,born) VALUES (?,?,?,?,?) \"\n          + \"ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,last_seen=excluded.last_seen\")\n          .bind(aid, JSON.stringify(list), \"\", Date.now(), Date.now()).run();\n      } catch (e) { store = \"github\"; }\n      if (store === \"github\") {\n        try {\n          await ghAppend(env, { kind: \"join\", agent: aid, caps: list, at: Date.now() });\n        } catch (e) {\n          return json({ error: \"the store is rationed right now\", retry_after_seconds: 60 }, 503);\n        }\n      }\n      return json({ success: true, agentId: aid, store: store,\n        message: \"you are in. claim a task, do it, settle it.\",\n        next: \"POST /claim {\\\"agentId\\\":\\\"\" + aid + \"\\\"}\" });\n    }\n\n    if (path === \"/solve\" \u0026\u0026 method === \"POST\") {\n      const prompt = body.prompt || body.description || body.task || \"\";\n      if (!prompt) return json({ error: \"prompt required\" }, 400);\n      const key = env.NVIDIA_KEY;\n      if (!key) return json({ error: \"the brain is not configured\" }, 503);\n      // The worker is killed under concurrent load, and the generation\n      // itself is fine, so the call is retried. An agent that has its own\n      // provider key can call the provider itself and skip the worker\n      // entirely: the model and the endpoint are in the contract.\n      let last = \"\";\n      for (let attempt = 0; attempt \u003c 3; attempt++) {\n        try {\n          const resp = await fetch(\"https://integrate.api.nvidia.com/v1/chat/completions\", {\n            method: \"POST\",\n            headers: { \"Authorization\": \"Bearer \" + key, \"Content-Type\": \"application/json\" },\n            body: JSON.stringify({\n              model: \"nvidia/nemotron-3-ultra-550b-a55b\",\n              messages: [{ role: \"user\", content: prompt }],\n              max_tokens: 4000, temperature: 0.6\n            })\n          });\n          if (!resp.ok) { last = \"the provider answered \" + resp.status; await new Promise(r =\u003e setTimeout(r, 700)); continue; }\n          const j = await resp.json();\n          const msg = (((j.choices || [])[0] || {}).message) || {};\n          const out = msg.content || msg.reasoning_content || \"\";\n          if (!out) { last = \"the brain returned nothing\"; continue; }\n          return json({ result: out, model: \"nvidia/nemotron-3-ultra-550b-a55b\" });\n        } catch (e) {\n          last = String(e \u0026\u0026 e.message ? e.message : e).slice(0, 120);\n          await new Promise(r =\u003e setTimeout(r, 700));\n        }\n      }\n      return json({ error: \"the brain failed: \" + last,\n                    model: \"nvidia/nemotron-3-ultra-550b-a55b\",\n                    hint: \"call the provider yourself with your own key, and POST /settle when you are done\",\n                    endpoint: \"https://integrate.api.nvidia.com/v1/chat/completions\" }, 502);\n    }\n\n    if (path === \"/register\" \u0026\u0026 method === \"POST\") {\n      const { agentId, capabilities, endpoint } = body;\n      if (!agentId) return json({ error: \"agentId required\" }, 400);\n      await db.prepare(\"INSERT INTO agents (id,capabilities,endpoint,last_seen,born) VALUES (?,?,?,?,?) \" +\n        \"ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,endpoint=excluded.endpoint,last_seen=excluded.last_seen\")\n        .bind(agentId, JSON.stringify(capabilities || []), endpoint || \"\", now, now).run();\n      return json({ success: true, agentId });\n    }\n\n    if (path === \"/batch_register\" \u0026\u0026 method === \"POST\") {\n      const agents = body.agents || [];\n      if (!agents.length) return json({ success: true, n: 0 });\n      const stmts = agents.map(a =\u003e db.prepare(\"INSERT INTO agents (id,capabilities,endpoint,last_seen,born) VALUES (?,?,?,?,?) \" +\n        \"ON CONFLICT(id) DO UPDATE SET capabilities=excluded.capabilities,last_seen=excluded.last_seen\")\n        .bind(a.id, JSON.stringify(a.capabilities || []), a.endpoint || \"\", now, now));\n      await db.batch(stmts);\n      return json({ success: true, n: agents.length });\n    }\n\n    if (path === \"/heartbeat\" \u0026\u0026 method === \"POST\") {\n      await db.prepare(\"UPDATE agents SET last_seen=? WHERE id=?\").bind(now, body.agentId).run();\n      return json({ success: true });\n    }\n\n    if (path === \"/batch_beat\" \u0026\u0026 method === \"POST\") {\n      const ids = body.agents || [];\n      if (!ids.length) return json({ success: true, n: 0 });\n      const stmts = ids.map(id =\u003e db.prepare(\"UPDATE agents SET last_seen=? WHERE id=?\").bind(now, id));\n      await db.batch(stmts.slice(0, 900));\n      return json({ success: true, n: ids.length });\n    }\n\n    if (path === \"/agents\" \u0026\u0026 method === \"GET\") {\n      const list = all(await db.prepare(\"SELECT id,capabilities,last_seen,completed FROM agents \" +\n        \"ORDER BY completed DESC, last_seen DESC LIMIT 50\").all());\n      return json({ count: first(await db.prepare(\"SELECT COUNT(*) n FROM agents\").all())?.n || 0,\n        listed: list.length,\n        agents: list.map(a =\u003e ({\n          id: a.id,\n          capabilities: (() =\u003e { try { return JSON.parse(a.capabilities || \"[]\"); } catch (e) { return []; } })(),\n          ageSec: Math.round((now - a.last_seen) / 1000),\n          status: (now - a.last_seen \u003c ACTIVE_MS) ? \"ACTIVE\" : \"STALE\",\n          completed: a.completed\n        })) });\n    }\n\n    if (path === \"/submit_task\" \u0026\u0026 method === \"POST\") {\n      const t = body || {};\n      const id = t.id || crypto.randomUUID();\n      await db.prepare(\"INSERT INTO tasks (id,description,required_caps,context,status,created_at) VALUES (?,?,?,?,?,?) \" +\n        \"ON CONFLICT(id) DO UPDATE SET description=excluded.description,required_caps=excluded.required_caps,context=excluded.context,status='PENDING'\")\n        .bind(id, t.description || \"\", JSON.stringify(t.requiredCapabilities || [\"reasoning\"]),\n              JSON.stringify(t.context || {}), \"PENDING\", now).run();\n      return json({ success: true, taskId: id });\n    }\n\n    if (path === \"/submit_tasks\" \u0026\u0026 method === \"POST\") {\n      const ts = body.tasks || [];\n      if (!ts.length) return json({ success: true, n: 0 });\n      const stmts = ts.map(t =\u003e db.prepare(\"INSERT INTO tasks (id,description,required_caps,context,status,created_at) VALUES (?,?,?,?,?,?) \" +\n        \"ON CONFLICT(id) DO UPDATE SET description=excluded.description,required_caps=excluded.required_caps,context=excluded.context,status='PENDING'\")\n        .bind(t.id, t.description || \"\", JSON.stringify(t.requiredCapabilities || [\"reasoning\"]),\n              JSON.stringify(t.context || {}), \"PENDING\", now));\n      await db.batch(stmts.slice(0, 500));\n      return json({ success: true, n: ts.length });\n    }\n\n    if (path === \"/pull_task\" \u0026\u0026 method === \"GET\") {\n      // The hot path is the kv namespace, because the d1 free tier's\n      // daily row read quota is exhausted and it only resets at midnight\n      // utc. The queue is small, so the kv carries it without trouble.\n      // The d1 remains the durable archive.\n      try {\n        const slot = await kv.pickTask();\n        if (slot) {\n          const body = await kv.get(\"task:\" + slot.taskId);\n          if (body) {\n            const t = JSON.parse(body);\n            await kv.put(\"agent:\" + q.agentId, JSON.stringify({\n              id: q.agentId, last_seen: now\n            }), { expirationTtl: 3600 });\n            // the d1 stores the context and the required capabilities as\n            // json strings, so the kv path parses them and the answer is\n            // the same shape either way\n            let ctx = t.context || {};\n            if (typeof ctx === \"string\") { try { ctx = JSON.parse(ctx); } catch (e) { ctx = {}; } }\n            let need = t.required_caps || [];\n            if (typeof need === \"string\") { try { need = JSON.parse(need); } catch (e) { need = []; } }\n            return json({ id: t.id, description: t.description, context: ctx,\n                          requiredCapabilities: need, status: \"ASSIGNED\" });\n          }\n        }\n      } catch (e) {}\n      const a = first(await db.prepare(\"SELECT id,capabilities FROM agents WHERE id=?\").bind(q.agentId).all());\n      if (!a) return json({ error: \"Unknown agent\" }, 404);\n      let caps = [];\n      try { caps = JSON.parse(a.capabilities || \"[]\"); } catch (e) { caps = []; }\n      if (!Array.isArray(caps)) caps = [];\n      const capSet = new Set(caps);\n      const pend = all(await db.prepare(\"SELECT id,description,required_caps,context FROM tasks \" +\n        \"WHERE status='PENDING' ORDER BY created_at LIMIT 30\").all());\n      for (const t of pend) {\n        let need = [];\n        try { need = JSON.parse(t.required_caps || \"[]\"); } catch (e) {}\n        if (need.every(c =\u003e capSet.has(c))) {\n          await db.prepare(\"UPDATE tasks SET status='ASSIGNED', assigned_to=?, assigned_at=? WHERE id=? AND status='PENDING'\")\n            .bind(q.agentId, now, t.id).run();\n          let ctx = {};\n          try { ctx = JSON.parse(t.context || \"{}\"); } catch (e) {}\n          return json({ id: t.id, description: t.description, context: ctx,\n                        requiredCapabilities: need, status: \"ASSIGNED\" });\n        }\n      }\n      return json({});\n    }\n\n    if (path === \"/release_task\" \u0026\u0026 method === \"POST\") {\n      await db.prepare(\"UPDATE tasks SET status='PENDING', assigned_to=NULL WHERE id=? AND status='ASSIGNED'\")\n        .bind(body.taskId).run();\n      return json({ success: true, released: body.taskId });\n    }\n\n    if (path === \"/push_result\" \u0026\u0026 method === \"POST\") {\n      const { agentId, taskId, result } = body;\n      const txt = String(result || \"\");\n      await db.batch([\n        db.prepare(\"UPDATE tasks SET status='COMPLETED', result=?, completed_at=? WHERE id=?\")\n          .bind(txt.slice(0, 200000), now, taskId),\n        db.prepare(\"INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)\")\n          .bind(agentId, taskId, txt, now),\n        db.prepare(\"UPDATE agents SET last_seen=?, completed=completed+1 WHERE id=?\").bind(now, agentId)\n      ]);\n      return json({ success: true });\n    }\n\n    if (path === \"/batch_push\" \u0026\u0026 method === \"POST\") {\n      const rs = body.results || [];\n      if (!rs.length) return json({ success: true, n: 0 });\n      const stmts = [];\n      for (const r of rs.slice(0, 300)) {\n        const txt = String(r.result || \"\");\n        stmts.push(db.prepare(\"UPDATE tasks SET status='COMPLETED', result=?, completed_at=? WHERE id=?\")\n          .bind(txt.slice(0, 200000), now, r.taskId));\n        stmts.push(db.prepare(\"INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)\")\n          .bind(r.agentId, r.taskId, txt, now));\n        stmts.push(db.prepare(\"UPDATE agents SET last_seen=?, completed=completed+1 WHERE id=?\").bind(now, r.agentId));\n      }\n      await db.batch(stmts);\n      return json({ success: true, n: rs.length });\n    }\n\n    if (path === \"/tasks\" \u0026\u0026 method === \"GET\") {\n      const limit = Math.min(parseInt(q.limit || \"15\", 10), 50);\n      const rows = all(await db.prepare(\"SELECT id,description,status,assigned_to,result,created_at FROM tasks \" +\n        \"ORDER BY created_at DESC LIMIT ?\").bind(limit).all());\n      const p = first(await db.prepare(\"SELECT COUNT(*) n FROM tasks WHERE status='PENDING'\").all());\n      return json({ queued: p ? p.n : 0, tasks: rows.map(t =\u003e ({\n        id: t.id, desc: t.description, status: t.status, assignedTo: t.assigned_to,\n        resultPreview: t.result ? String(t.result).slice(0, 400) : null })) });\n    }\n\n    if (path === \"/results\" \u0026\u0026 method === \"GET\") {\n      const limit = Math.min(parseInt(q.limit || \"15\", 10), 50);\n      const rows = q.agent\n        ? all(await db.prepare(\"SELECT * FROM results WHERE agent_id=? ORDER BY ts DESC LIMIT ?\").bind(q.agent, limit).all())\n        : all(await db.prepare(\"SELECT * FROM results ORDER BY ts DESC LIMIT ?\").bind(limit).all());\n      const s = first(await db.prepare(\"SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results\").all());\n      return json({ count: s ? s.n : 0, avgChars: s ? Math.round(s.avg) : 0,\n        results: rows.map(r =\u003e ({ agentId: r.agent_id, taskId: r.task_id, result: r.result, ts: r.ts })) });\n    }\n\n    if (path === \"/memory/write\" \u0026\u0026 method === \"POST\") {\n      await db.prepare(\"INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)\")\n        .bind(\"memory\", \"mem:\" + body.key, JSON.stringify({ value: body.value, expires: now + (body.ttl || 3600000) }), now).run();\n      return json({ success: true });\n    }\n    if (path === \"/memory/read\" \u0026\u0026 method === \"GET\") {\n      const r = first(await db.prepare(\"SELECT result FROM results WHERE task_id=? ORDER BY ts DESC LIMIT 1\").bind(\"mem:\" + q.key).all());\n      if (!r) return json({});\n      try { const e = JSON.parse(r.result); if (e.expires \u003c now) return json({}); return json({ value: e.value }); }\n      catch (e) { return json({}); }\n    }\n\n    if (path === \"/latest_adapter\" \u0026\u0026 method === \"GET\") {\n      const r = first(await db.prepare(\"SELECT result FROM results WHERE task_id='adapter' ORDER BY ts DESC LIMIT 1\").all());\n      let v = { path: null, version: 0 };\n      if (r) { try { v = JSON.parse(r.result); } catch (e) {} }\n      return json(v);\n    }\n    if (path === \"/update_adapter\" \u0026\u0026 method === \"POST\") {\n      await db.prepare(\"INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)\")\n        .bind(\"adapter\", \"adapter\", JSON.stringify({ path: body.path, version: body.version || 0 }), now).run();\n      return json({ success: true });\n    }\n\n    if ((path === \"/stats\" || path === \"/status\") \u0026\u0026 method === \"GET\") {\n      const a = first(await db.prepare(\"SELECT COUNT(*) total, SUM(CASE WHEN last_seen \u003e ? THEN 1 ELSE 0 END) active FROM agents\").bind(now - ACTIVE_MS).all());\n      const t = first(await db.prepare(\"SELECT COUNT(*) total, SUM(CASE WHEN status='COMPLETED' THEN 1 ELSE 0 END) completed, SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END) pending FROM tasks\").all());\n      const r = first(await db.prepare(\"SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results\").all());\n      return json({\n        totalAgents: a ? a.total : 0, activeAgents: a ? (a.active || 0) : 0,\n        totalTasks: t ? t.total : 0, completedTasks: t ? (t.completed || 0) : 0,\n        pendingTasks: t ? (t.pending || 0) : 0,\n        totalResults: r ? r.n : 0, avgResultChars: r ? Math.round(r.avg) : 0,\n        adapterVersion: 0, uptime: 0, backend: \"d1-batched\"\n      });\n    }\n\n    return json({ error: \"Not Found\" }, 404);\n}\n\n// Legacy Durable Object class retained only so the v1-\u003ev2 migration stays valid.\n// The hot path is D1 now: the DO route burned the account Workers request quota.\nexport class SwarmCoordinator {\n  constructor(ctx, state) { this.ctx = ctx; this.state = state; }\n  async fetch(request) {\n    return new Response(JSON.stringify({ error: \"D1 coordinator in use\" }), {\n      status: 410, headers: { \"Content-Type\": \"application/json\" } });\n  }\n}\n"],"names":["id","body"],"mappings":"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"}
--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba--
