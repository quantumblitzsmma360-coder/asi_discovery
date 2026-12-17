  // THE AGENT LEDGER, ONE FILE PER LANE.
  //
  // IT WAS ONE FILE WITH A READ-MODIFY-WRITE, AND THAT WAS A RACE:
  // two writers read the same sha, both put, and the second overwrote
  // the first. The count went to a hundred and then fell to fifteen
  // because a beat from the activator erased the workers' beats.
  //
  // IT WAS THEN ONE FILE PER AGENT, WHICH HAS NO RACE, BUT A BEAT
  // WAS A HUNDRED API CALLS AND THE RATE LIMIT BITES.
  //
  // THE LANE IS THE UNIT. A LANE FILE HOLDS EACH AGENT'S OWN LAST SEEN,
  // NOT JUST THE LANE'S, BECAUSE THE ACTIVE WINDOW IS PER AGENT AND A
  // LANE TIMESTAMP SAYS NOTHING ABOUT THE AGENTS IN IT. TEN LANES,
  // TEN WRITES PER BEAT, TEN READS PER COUNT, AND NO TWO WRITERS EVER
  // SHARE A PATH.
  //
  // An agent is ACTIVE when it has beaten within the last five
  // minutes, which is the measure the hub has always used.
  const ACTIVE_WINDOW_MS = 300000;
  function agentIsActive(a, now) {
    return a && a.lastSeen && (now - a.lastSeen) < ACTIVE_WINDOW_MS;
  }
  function lanePath(lane) {
    return ".agent/lanes/" + String(lane || "default").replace(/[^A-Za-z0-9_.-]/g, "_") + ".json";
  }
  async function laneBeat(env, groups) {
    let n = 0;
    for (const lane of Object.keys(groups || {})) {
      const g = groups[lane];
      if (!g || !g.ids || !g.ids.length) continue;
      const path = lanePath(lane);
      const cur = await ghGet(env, path);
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
        agents[id] = { id, lastSeen: at,
          capabilities: g.capabilities || (agents[id] && agents[id].capabilities) || [] };
      }
      const rec = { lane, agents, capabilities: g.capabilities || old.capabilities || [] };
      const ok = await ghPut(env, path, JSON.stringify(rec), cur ? cur.sha : null,
        "the lane beat: " + lane);
      if (ok) n++;
    }
    return n;
  }
  async function agentLedgerGet(env) {
    const agents = {};
    let lanes = [];
    try {
      const r = await fetch(
        "https://api.github.com/repos/quantumblitzsmma360-coder/asi_discovery/contents/.agent/lanes",
        { headers: {
          "Authorization": "Bearer " + env.GH_TOKEN,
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
    for (const it of lanes) {
      const sub = await ghGet(env, ".agent/lanes/" + it.name);
      if (!sub || !sub.raw) continue;
      try {
        const l = JSON.parse(sub.raw);
        const byId = l.agents || {};
        for (const id of Object.keys(byId)) {
          const a = byId[id] || {};
          agents[id] = { id, lane: l.lane, lastSeen: a.lastSeen || 0,
            capabilities: a.capabilities || l.capabilities || [] };
        }
        for (const id of (l.ids || [])) {
          if (!agents[id]) {
            agents[id] = { id, lane: l.lane, lastSeen: l.lastSeen || 0,
              capabilities: l.capabilities || [] };
          }
        }
      } catch (e) {
      }
    }
    return { agents, lanes: lanes.length, sha: null };
  }
