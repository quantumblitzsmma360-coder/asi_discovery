    if (path === "/register" && method === "POST") {
      const { agentId, capabilities, endpoint } = body;
      if (!agentId) return json({ error: "agentId required" }, 400);
      const lane = body.lane || "default";
      const n = await laneBeat(env, { [lane]: { ids: [agentId], at: now,
        capabilities: capabilities || [] } });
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
        const id = typeof a === "string" ? a : (a && a.id);
        if (!id) continue;
        const lane = (typeof a === "object" && a.lane) || "default";
        if (!groups[lane]) groups[lane] = { ids: [], at: now };
        groups[lane].ids.push(id);
        groups[lane].at = now;
      }
      const n = await laneBeat(env, groups);
      return json({ success: true, n: agents.length, lanes: Object.keys(groups).length, written: n });
    }
    if (path === "/agents" && method === "GET") {
      const led = await agentLedgerRefresh(env);
      const list = Object.values(led.agents).sort((x, y) => (y.lastSeen || 0) - (x.lastSeen || 0));
      return json({
        count: list.length,
        listed: Math.min(list.length, 50),
        agents: list.slice(0, 50).map((a) => ({
          id: a.id,
          capabilities: a.capabilities || [],
          ageSec: Math.round((now - (a.lastSeen || a.born || now)) / 1000),
          status: agentIsActive(a, now) ? "ACTIVE" : "STALE",
          completed: a.completed || 0
        }))
      });
    }
    if ((path === "/stats" || path === "/status") && method === "GET") {
      const led = await agentLedgerRefresh(env);
      const aList = Object.values(led.agents);
      const a = { total: aList.length, active: aList.filter(x => agentIsActive(x, now)).length };
      let t = null;
      let r = null;
      try {
        t = first(await db.prepare("SELECT COUNT(*) total, SUM(CASE WHEN status='COMPLETED' THEN 1 ELSE 0 END) completed, SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END) pending FROM tasks").all());
      } catch (e) {
      }
      try {
        r = first(await db.prepare("SELECT COUNT(*) n, COALESCE(AVG(LENGTH(result)),0) avg FROM results").all());
      } catch (e) {
      }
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
        backend: "github-ledger"
      });
    }
