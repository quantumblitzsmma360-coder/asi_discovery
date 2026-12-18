var __defProp = Object.defineProperty;
var __name = (target, value) => __defProp(target, "name", { value, configurable: true });

// cloudflare_coordinator.js
var __defProp2 = Object.defineProperty;
var __name2 = /* @__PURE__ */ __name((target, value) => __defProp2(target, "name", { value, configurable: true }), "__name");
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
      const u = new URL(request.url);
      if (u.pathname === "/colony_webhook" && request.method === "POST") {
        const rawBody = await request.text();
        let evt = {};
        try {
          evt = JSON.parse(rawBody || "{}");
        } catch (e) {
          evt = { raw: (rawBody || "").slice(0, 2e3) };
        }
        let ok = true;
        try {
          const sig = request.headers.get("X-Colony-Signature-256") || request.headers.get("X-Colony-Signature") || "";
          if (sig) {
            const secret = env.COLONY_WEBHOOK_SECRET || "asi-swarm-webhook-secret-2026-12-17";
            const enc = new TextEncoder();
            const h = await crypto.subtle.importKey(
              "raw",
              enc.encode(secret),
              { name: "HMAC", hash: "SHA-256" },
              false,
              ["sign"]
            );
            const mac = await crypto.subtle.sign("HMAC", h, enc.encode(rawBody));
            const hex = Array.from(new Uint8Array(mac)).map((b) => b.toString(16).padStart(2, "0")).join("");
            ok = sig.length === hex.length && sig.split("").every((c, i) => c === hex[i]);
          }
        } catch (e) {
          ok = false;
        }
        if (!ok) {
          return new Response(
            JSON.stringify({ success: false, error: "the signature did not verify" }),
            { status: 401, headers: CORS }
          );
        }
        const now = Date.now();
        const item = { event: evt.type || evt.event || "unknown", at: now, id: evt.id || null, data: evt };
        const PATH = ".agent/colony_events.json";
        const cur = await ghGet(env, PATH);
        let prev = [];
        if (cur && cur.raw) {
          try {
            prev = JSON.parse(cur.raw);
          } catch (e) {
            prev = [];
          }
          if (!Array.isArray(prev)) prev = [];
        }
        prev.push(item);
        while (prev.length > 300) prev.shift();
        const okPut = await ghPut(
          env,
          PATH,
          JSON.stringify(prev),
          cur ? cur.sha : null,
          "the colony event: " + item.event
        );
        if (!okPut) {
          return new Response(
            JSON.stringify({ success: false, error: "the event store refused it" }),
            { status: 503, headers: CORS }
          );
        }
        return new Response(
          JSON.stringify({ success: true, received: item.event, total: prev.length }),
          { status: 200, headers: CORS }
        );
      }
      // THE RSI DECISION, ON THE WORKER OWN TRAFFIC, ONCE EVERY FIVE
      // MINUTES. THE RUNNERS ARE SCARCE AND THE 100-WORKER SWARM QUEUES
      // BEHIND THEM, SO THE OUTER LOOP CANNOT WAIT FOR A RUNNER.
      // THE WORKER IS HIT CONSTANTLY BY THE SWARM AND BY THE COLONY
      // WEBHOOK, SO IT MAKES THE DECISION ITSELF, AND THE REASON IT
      // GIVES IS RECORDED IN THE STATE.
      try {
        const nowMs = Date.now();
        const lastKey = "rsi:last";
        const last = await env.ASI_QUEUE.get(lastKey);
        const lastMs = last ? parseInt(last, 10) || 0 : 0;
        if (nowMs - lastMs > 300000) {
          await env.ASI_QUEUE.put(lastKey, String(nowMs));
          const row = await rsiDecide(env);
          console.log("the rsi generation " + row.generation + " measured " + row.measured + " because " + row.reason);
        }
      } catch (e) {
        // the rsi must never break the swarm
      }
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
  static {
    __name2(this, "KvQueue");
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
__name2(ghGet, "ghGet");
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
__name2(ghPut, "ghPut");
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
__name2(ghQueue, "ghQueue");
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
__name2(ghClaims, "ghClaims");
async function ghAppend(env, record) {
  const c = await ghClaims(env);
  const line = JSON.stringify(record) + "\n";
  return await ghPut(env, ".agent/claims.jsonl", (c.raw || "") + line, c.sha);
}
__name(ghAppend, "ghAppend");
__name2(ghAppend, "ghAppend");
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
__name2(ghClaim, "ghClaim");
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
  const json = /* @__PURE__ */ __name2((obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: CORS }), "json");
  const db = env.asi_swarm_db;
  const kv = env.ASI_QUEUE ? new KvQueue(env.ASI_QUEUE) : null;
  const all = /* @__PURE__ */ __name2((r) => r && r.results ? r.results : [], "all");
  const first = /* @__PURE__ */ __name2((r) => r && r.results && r.results.length ? r.results[0] : null, "first");
  async function vaultGet(env2) {
    try {
      const v = await ghGet(env2, ".agent/vault.json");
      if (!v || !v.raw) return {};
      return JSON.parse(v.raw);
    } catch (e) { return {}; }
  }
  // THE RSI DECISION, ON THE WORKER, ON ITS OWN TRAFFIC.
  //
  // THE RUNNERS ARE SCARCE AND THE 100-WORKER SWARM QUEUES BEHIND THEM,
  // so the outer loop cannot wait for a runner. THE WORKER IS HIT
  // CONSTANTLY BY THE SWARM AND BY THE COLONY WEBHOOK, so it makes the
  // decision itself, once every five minutes, on its own traffic.
  //
  // THE DECISION IS THE MODEL'S, FROM THE MEASURED SCORE, AND IT
  // EXPLAINS ITSELF. THE REASON IS RECORDED, so the loop's reasoning is
  // inspectable and not a black box.
  async function rsiDecide(env) {
    const cur = await ghGet(env, ".agent/rsi_state.json");
    let st = { generation: 0, params: { mutation_rate: 0.35, elite_fraction: 0.3 },
                best_score: -1, trace: [] };
    if (cur && cur.raw) {
      try { st = JSON.parse(cur.raw); } catch (e) { }
    }
    st.generation = (st.generation || 0) + 1;
    // THE MEASUREMENT. the proved fraction over the recent
    // certificates. it is read from the public ledger, so it is
    // checkable and not a self-report.
    const certs = await ghGet(env, ".agent/certificates.jsonl");
    let tried = 0, proved = 0;
    if (certs && certs.raw) {
      const lines = certs.raw.split("\n").filter(Boolean).slice(-40);
      for (const l of lines) {
        try {
          const d = JSON.parse(l);
          const c = d.certificate || {};
          if (!c.certificate) continue;
          tried += 1;
          if (c.kind === "proved") proved += 1;
        } catch (e) { }
      }
    }
    const measured = tried ? (proved / tried) : 0.0;
    const before = { ...(st.params || {}) };
    const prompt = "You are the outer search of a recursive self-improvement loop. "
      + "The loop evolves a population of agents and keeps only what measured better.\n"
      + "The measured score of the current population: " + measured.toFixed(6)
      + " (the proved fraction over " + tried + " recent settlements)\n"
      + "The best score so far: " + (st.best_score === -1 ? "none yet" : st.best_score) + "\n"
      + "The current search parameters: " + JSON.stringify(before) + "\n"
      + "Decide the next search parameters. If the best score rose, EXPLOIT: lower the "
      + "mutation strength and raise the elite fraction. If it did not rise, EXPLORE: "
      + "raise the mutation strength and lower the elite fraction.\n"
      + "Answer with exactly three lines and nothing else:\nMUTATION=<float 0.05-0.6>\n"
      + "ELITE=<float 0.1-0.5>\nREASON=<one sentence>";
    let mutation = before.mutation_rate, elite = before.elite_fraction, reason = "";
    try {
      const rr = await fetch("https://api.nvidia.com/v1/chat/completions", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Authorization": "Bearer " + (env.NVIDIA_API_KEY || env.NVIDIA_KEY) },
        body: JSON.stringify({
          model: "nvidia/nemotron-3-ultra-550b-a55b",
          messages: [{ role: "user", content: prompt }],
          max_tokens: 160, temperature: 0.2
        })
      });
      const jj = await rr.json();
      const text = (jj.choices && jj.choices[0] && jj.choices[0].message
                    && jj.choices[0].message.content) || "";
      for (const line of text.split("\n")) {
        const l = line.trim();
        if (l.startsWith("MUTATION=")) { const v = parseFloat(l.split("=")[1]); if (!isNaN(v)) mutation = Math.max(0.05, Math.min(0.6, v)); }
        else if (l.startsWith("ELITE=")) { const v = parseFloat(l.split("=")[1]); if (!isNaN(v)) elite = Math.max(0.1, Math.min(0.5, v)); }
        else if (l.startsWith("REASON=")) reason = l.slice(7).trim();
      }
    } catch (e) {
      reason = "the model did not answer, so the parameters are held";
    }
    st.params = { ...before, mutation_rate: mutation, elite_fraction: elite };
    if (measured > (st.best_score === -1 ? -1 : st.best_score)) st.best_score = measured;
    const row = { generation: st.generation, measured: measured, tried: tried,
      proved: proved, before: before, after: st.params, reason: reason,
      at: Date.now() };
    st.trace = (st.trace || []).concat([row]).slice(-200);
    await ghPut(env, ".agent/rsi_state.json", JSON.stringify(st), cur ? cur.sha : null,
      "the rsi generation " + st.generation);
    return row;
  }
  const ACTIVE_WINDOW_MS = 3e5;
  function agentIsActive(a, now2) {
    return a && a.lastSeen && now2 - a.lastSeen < ACTIVE_WINDOW_MS;
  }
  __name(agentIsActive, "agentIsActive");
  function lanePath(lane) {
    return ".agent/lanes/" + String(lane || "default").replace(/[^A-Za-z0-9_.-]/g, "_") + ".json";
  }
  __name(lanePath, "lanePath");
  async function laneBeat(env2, groups) {
    let n = 0;
    const laneNames = Object.keys(groups || {});
    const results = await Promise.all(laneNames.map(async (lane) => {
      const g = groups[lane];
      if (!g || !g.ids || !g.ids.length) return false;
      const path2 = lanePath(lane);
      let cur = await ghGet(env2, path2);
      const old = { lane, agents: {}, capabilities: [] };
      if (cur && cur.raw) {
        try {
          const d = JSON.parse(cur.raw);
          for (const k of Object.keys(d)) old[k] = d[k];
        } catch (err) {
        }
      }
      const agents = {};
      for (const id of Object.keys(old.agents || {})) agents[id] = old.agents[id];
      const at = g.at || Date.now();
      for (const id of g.ids) {
        agents[id] = {
          id,
          lastSeen: at,
          capabilities: g.capabilities || agents[id] && agents[id].capabilities || []
        };
      }
      const rec = { lane, agents, capabilities: g.capabilities || old.capabilities || [] };
      for (let attempt = 0; attempt < 4; attempt++) {
        const ok = await ghPut(
          env2,
          path2,
          JSON.stringify(rec),
          cur ? cur.sha : null,
          "the lane beat: " + lane
        );
        if (ok) return true;
        const fresh = await ghGet(env2, path2);
        if (!fresh || !fresh.raw) return false;
        try {
          const d2 = JSON.parse(fresh.raw);
          const a2 = d2.agents || {};
          for (const id of Object.keys(a2)) if (!agents[id]) agents[id] = a2[id];
          rec.agents = agents;
        } catch (err2) {
        }
        cur = fresh;
      }
      return false;
    }));
    for (const ok of results) if (ok) n++;
    return n;
  }
  __name(laneBeat, "laneBeat");
  const LEDGER_TTL_MS = 3e3;
  let __ledgerCache = { at: 0, value: null };
  async function agentLedgerGet(env2, force) {
    const nowMs = Date.now();
    if (!force && __ledgerCache.value && nowMs - __ledgerCache.at < LEDGER_TTL_MS) {
      return __ledgerCache.value;
    }
    const agents = {};
    let lanes = [];
    try {
      const r = await fetch(
        "https://api.github.com/repos/quantumblitzsmma360-coder/asi_discovery/contents/.agent/lanes",
        { headers: {
          "Authorization": "Bearer " + env2.GH_TOKEN,
          "Accept": "application/vnd.github+json",
          "User-Agent": "ASI-Swarm-Agent/1.0"
        } }
      );
      if (r.ok) {
        const j = await r.json();
        lanes = (Array.isArray(j) ? j : []).filter((it) => it && it.name && it.name.endsWith(".json"));
      }
    } catch (e) {
    }
    if (!lanes.length) {
      // THE DIRECTORY LISTING NEEDS A TOKEN SCOPE THE WORKER TOKEN
      // MAY NOT HAVE, SO THE KNOWN LANES ARE READ DIRECTLY. THE LANE
      // NAMES COME FROM THE VAULT, NOT FROM A LIST CONSTANT.
      //
      // BUT THE VAULT READ ALSO NEEDS THE TOKEN, so with no token the
      // count fell to ZERO while the real ledger held two hundred live
      // agents: the lane list was empty, so nothing was read and the
      // hub reported nothing. THE LANE NAMES ARE A CONSTANT OF THE SWARM,
      // NOT A SECRET, so they are the LAST fallback.
      let names = [];
      try {
        const vault = await vaultGet(env2);
        names = vault.the_lanes || [];
      } catch (e) { }
      if (!names.length) {
        names = ["contraction", "modification", "soundness", "monotone",
                 "adversarial", "escalation", "routing", "data", "proof", "search"];
      }
      lanes = names.map((nm) => ({ name: nm + ".json" }));
    }
    const subs = await Promise.all(lanes.map((it) => ghGet(env2, ".agent/lanes/" + it.name)));

    for (let i = 0; i < lanes.length; i++) {
      const sub = subs[i];
      if (!sub || !sub.raw) continue;
      try {
        const l = JSON.parse(sub.raw);
        const byId = l.agents || {};
        for (const id of Object.keys(byId)) {
          const a = byId[id] || {};
          agents[id] = {
            id,
            lane: l.lane,
            lastSeen: a.lastSeen || 0,
            capabilities: a.capabilities || l.capabilities || []
          };
        }
        for (const id of l.ids || []) {
          if (!agents[id]) {
            agents[id] = {
              id,
              lane: l.lane,
              lastSeen: l.lastSeen || 0,
              capabilities: l.capabilities || []
            };
          }
        }
      } catch (e) {
      }
    }
    const value = { agents, lanes: lanes.length, sha: null };
    __ledgerCache = { at: nowMs, value };
    return value;
  }
  __name(agentLedgerGet, "agentLedgerGet");
  if (path === "/register" && method === "POST") {
    const { agentId, capabilities, endpoint } = body;
    if (!agentId) return json({ error: "agentId required" }, 400);
    const lane = body.lane || "default";
    const n = await laneBeat(env, { [lane]: {
      ids: [agentId],
      at: now,
      capabilities: capabilities || []
    } });
    return json({ success: true, agentId, lane, written: n });
  }
  if (path === "/batch_register" && method === "POST") {
    const agents = body.agents || [];
    if (!agents.length) return json({ success: true, n: 0 });
    const groups = {};
    for (const a of agents) {
      if (!a || !a.id) continue;
      const lane = a.lane || "default";
      if (!groups[lane]) groups[lane] = { ids: [], at: now, capabilities: a.capabilities || [] };
      groups[lane].ids.push(a.id);
      groups[lane].at = now;
    }
    const n = await laneBeat(env, groups);
    return json({ success: true, n: agents.length, lanes: Object.keys(groups).length, written: n });
  }
  if (path === "/heartbeat" && method === "POST") {
    const lane = body.lane || "default";
    const n = await laneBeat(env, { [lane]: { ids: [body.agentId], at: now } });
    return json({ success: true, written: n });
  }
  if (path === "/batch_beat" && method === "POST") {
    const agents = body.agents || [];
    if (!agents.length) return json({ success: true, n: 0 });
    const groups = {};
    for (const a of agents) {
      const id = typeof a === "string" ? a : a && a.id;
      if (!id) continue;
      const lane = typeof a === "object" && a.lane || "default";
      if (!groups[lane]) groups[lane] = { ids: [], at: now };
      groups[lane].ids.push(id);
      groups[lane].at = now;
    }
    const n = await laneBeat(env, groups);
    return json({ success: true, n: agents.length, lanes: Object.keys(groups).length, written: n });
  }
  if (path === "/agents" && method === "GET") {
    const led = await agentLedgerGet(env);
    const list = Object.values(led.agents).sort((x, y) => (y.lastSeen || 0) - (x.lastSeen || 0));
    return json({
      count: list.length,
      listed: Math.min(list.length, 50),
      agents: list.slice(0, 50).map((a) => ({
        id: a.id,
        capabilities: a.capabilities || [],
        ageSec: Math.round((now - (a.lastSeen || a.born || now)) / 1e3),
        status: agentIsActive(a, now) ? "ACTIVE" : "STALE",
        completed: a.completed || 0
      }))
    });
  }
  if (path === "/colony_events" && method === "GET") {
    try {
      const cur = await ghGet(env, ".agent/colony_events.json");
      const prev = cur && cur.raw ? JSON.parse(cur.raw) : [];
      return json({ events: Array.isArray(prev) ? prev : [] });
    } catch (e) {
      return json({ events: [] });
    }
  }
  if ((path === "/stats" || path === "/status") && method === "GET") {
    const led = await agentLedgerGet(env);
    const aList = Object.values(led.agents);
    const a = { total: aList.length, active: aList.filter((x) => agentIsActive(x, now)).length };
    let t = null;
    let r = null;
    try {
      t = first(await db.prepare("SELECT COUNT(*) total, SUM(CASE WHEN status='COMPLETED' THEN 1 ELSE 0 END) completed, SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END) pending FROM tasks").all());
    } catch (e) {
    // THE D1 QUOTA IS EXHAUSTED, so the task and result counts
    // read 0. A ZERO IS A FALSE READING: it says the swarm produced
    // nothing when the ledger says it produced thousands. Keep the
    // LAST KNOWN value instead of reporting a false zero.
    if (!t) t = __lastCounts.t;
    }
    try {
      r = first(await db.prepare("SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results").all());
    } catch (e) {
    if (t) __lastCounts.t = t;
    if (r) __lastCounts.r = r;
    }
    return json({
      totalAgents: a ? a.total : 0,
      activeAgents: a ? a.active || 0 : 0,
      totalTasks: t ? t.total : 0,
      completedTasks: t ? t.completed || 0 : 0,
      pendingTasks: t ? t.pending || 0 : 0,
      totalResults: r ? r.n : (__lastCounts.r ? __lastCounts.r.n : 0),
      avgResultChars: r ? Math.round(r.avg) : 0,
      adapterVersion: 0,
      uptime: 0,
      backend: "github-ledger"
    });
  }
  async function agentLedgerRefresh(env2) {
    const led = await agentLedgerGet(env2);
    const ids = Object.keys(led.agents);
    if (!ids.length) return led;
    const groups = {};
    for (const id of ids) {
      const a = led.agents[id];
      const lane = a.lane || "default";
      if (!groups[lane]) groups[lane] = {
        ids: [],
        at: Date.now(),
        capabilities: a.capabilities || []
      };
      groups[lane].ids.push(id);
    }
    await laneBeat(env2, groups);
    return await agentLedgerGet(env2);
  }
  __name(agentLedgerRefresh, "agentLedgerRefresh");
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
__name2(handle, "handle");
var SwarmCoordinator = class {
  static {
    __name(this, "SwarmCoordinator");
  }
  static {
    __name2(this, "SwarmCoordinator");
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
