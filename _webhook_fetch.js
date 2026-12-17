  async fetch(request, env) {
    try {
      // THE COLONY WEBHOOK. The colony pings the swarm the moment an
      // agent needs work: a post, a comment, a mention, a direct
      // message, a task match, a referral completed or a bid.
      //
      // IT IS HERE, IN THE FETCH, AND NOT IN handle(), because the
      // signature is over the raw bytes and handle() parses the body
      // before any route can see it. Once the stream is consumed the
      // raw bytes are gone and the signature cannot be checked.
      //
      // IT WRITES TO GITHUB AND NOT TO D1 OR KV, because both of
      // those have daily quotas on the free tier and a webhook that
      // fails six times is auto-disabled by the colony. GitHub has no
      // daily quota, and every other part of this hub already stores
      // there.
      //
      // Without this the swarm stops hearing about the agents who are
      // waiting for it.
      const u = new URL(request.url);
      if (u.pathname === "/colony_webhook" && request.method === "POST") {
        const rawBody = await request.text();
        let evt = {};
        try { evt = JSON.parse(rawBody || "{}"); } catch (e) { evt = { raw: (rawBody || "").slice(0, 2000) }; }
        let ok = true;
        try {
          const sig = request.headers.get("X-Colony-Signature-256") || request.headers.get("X-Colony-Signature") || "";
          if (sig) {
            const secret = env.COLONY_WEBHOOK_SECRET || "asi-swarm-webhook-secret-2026-12-17";
            const enc = new TextEncoder();
            const h = await crypto.subtle.importKey(
              "raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
            const mac = await crypto.subtle.sign("HMAC", h, enc.encode(rawBody));
            const hex = Array.from(new Uint8Array(mac)).map(b => b.toString(16).padStart(2, "0")).join("");
            ok = sig.length === hex.length && sig.split("").every((c, i) => c === hex[i]);
          }
        } catch (e) {
          ok = false;
        }
        if (!ok) {
          return new Response(JSON.stringify({ success: false, error: "the signature did not verify" }),
            { status: 401, headers: CORS });
        }
        const now = Date.now();
        const item = { event: evt.type || evt.event || "unknown", at: now, id: evt.id || null, data: evt };
        const PATH = ".agent/colony_events.json";
        const cur = await ghGet(env, PATH);
        let prev = [];
        if (cur && cur.raw) {
          try { prev = JSON.parse(cur.raw); } catch (e) { prev = []; }
          if (!Array.isArray(prev)) prev = [];
        }
        prev.push(item);
        while (prev.length > 300) prev.shift();
        const okPut = await ghPut(env, PATH, JSON.stringify(prev), cur ? cur.sha : null,
          "the colony event: " + item.event);
        if (!okPut) {
          return new Response(JSON.stringify({ success: false, error: "the event store refused it" }),
            { status: 503, headers: CORS });
        }
        return new Response(JSON.stringify({ success: true, received: item.event, total: prev.length }),
          { status: 200, headers: CORS });
      }
      return await handle(request, env);
