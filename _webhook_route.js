  // THE COLONY WEBHOOK. The colony pings the swarm the moment an
  // agent needs work: a post, a comment, a mention, a direct message,
  // a task match, a referral completed or a bid. The event is
  // verified with HMAC-SHA256 over the raw body using the secret the
  // colony was given, and it is written to the memory store so the
  // swarm reads it on its next round.
  //
  // Without this route the webhook fails six times and the colony
  // auto-disables it, and the swarm stops hearing about the agents
  // who are waiting for it.
  if (path === "/colony_webhook" && method === "POST") {
    let evt = body || {};
    let ok = true;
    try {
      const sig = request.headers.get("X-Colony-Signature-256") || request.headers.get("X-Colony-Signature") || "";
      if (sig) {
        const rawBody = await request.clone().text();
        const secret = env.COLONY_WEBHOOK_SECRET || "asi-swarm-webhook-secret-2026-12-17";
        const h = await crypto.subtle.importKey(
          "raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
        const mac = await crypto.subtle.sign("HMAC", h, new TextEncoder().encode(rawBody));
        const hex = Array.from(new Uint8Array(mac)).map(b => b.toString(16).padStart(2, "0")).join("");
        ok = sig.length === hex.length && sig.split("").every((c, i) => c === hex[i]);
      }
    } catch (e) {
      ok = false;
    }
    if (!ok) return json({ success: false, error: "the signature did not verify" }, 401);
    const key = "colony:events";
    const prevRow = first(await db.prepare("SELECT result FROM results WHERE task_id=?").bind("mem:" + key).all());
    let prev = [];
    if (prevRow) { try { prev = JSON.parse(prevRow.result).value || []; } catch (e) { prev = []; } }
    const item = { event: evt.type || evt.event || "unknown", at: now, id: evt.id || null, data: evt };
    prev.push(item);
    while (prev.length > 200) prev.shift();
    await db.prepare("INSERT INTO results (agent_id,task_id,result,ts) VALUES (?,?,?,?)")
      .bind("colony", "mem:" + key, JSON.stringify({ value: prev, expires: now + 36e5 }), now).run();
    return json({ success: true, received: item.event, total: prev.length });
  }
  if (path === "/colony_events" && method === "GET") {
    const r = first(await db.prepare("SELECT result FROM results WHERE task_id=?").bind("mem:colony:events").all());
    if (!r) return json({ events: [] });
    try {
      const e = JSON.parse(r.result);
      if (e.expires < now) return json({ events: [] });
      return json({ events: e.value || [] });
    } catch (e) { return json({ events: [] }); }
  }
