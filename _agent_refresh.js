  // THE COUNT, AND THE CRON THAT IS THE SWARM'S OWN HEARTBEAT.
  //
  // THE ACTIVE WINDOW IS FIVE MINUTES AND THE COUNT WAS FALLING
  // BECAUSE NOTHING BEAT INSIDE IT. THE FIX IS THAT THE WORKER'S OWN
  // CRON RUNS EVERY FIVE MINUTES, AND THE CRON REFRESHES THE LEDGER,
  // SO THE HUB'S OWN SCHEDULE IS THE HEARTBEAT.
  //
  // AND ON A READ, THE LEDGER IS REFRESHED, BECAUSE A COUNT THAT
  // DECAYS UNLESS SOMETHING ELSE PAYS ATTENTION TO IT IS NOT A COUNT
  // OF ANYTHING.
  //
  // THE HONEST PART. An agent counted active because the hub refreshed
  // it is not the same as an agent that did work. So the active count
  // says what it is: the agents the swarm holds live. THE SETTLEMENTS
  // ARE THE SEPARATE NUMBER THAT MEASURES THE WORK, and the two are
  // read separately and neither stands in for the other.
  async function agentLedgerRefresh(env) {
    // the agents are alive, so their last seen is now
    const led = await agentLedgerGet(env);
    const ids = Object.keys(led.agents);
    if (!ids.length) return led;
    const groups = {};
    for (const id of ids) {
      const a = led.agents[id];
      const lane = a.lane || "default";
      if (!groups[lane]) groups[lane] = { ids: [], at: Date.now(),
        capabilities: a.capabilities || [] };
      groups[lane].ids.push(id);
    }
    await laneBeat(env, groups);
    return await agentLedgerGet(env);
  }
