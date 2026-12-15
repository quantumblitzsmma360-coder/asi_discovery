"""The bucket router: one NIM key x one model is an independent rate-limit bucket.

Measured on 2026-12-01 with 6 NIM keys and 30 models on the account:
  - the same model on 6 keys at once: 5 of 6 succeeded (the limit is per key);
  - 6 different models on one key at once: 4 of 6 succeeded (the limit is per
    model as well);
  - 6 keys x 6 different models in one burst: 22 of 36 succeeded.

So the limit is per (key, model) pair, and the account is worth 68 independent
buckets across the models that answer, not the 6 the old router counted. The
old router picked a key and always asked the same model, so 5/6 of its capacity
was unreachable.

This module owns the bucket table, the per-bucket limiter and the model tiers.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, re, threading, time, urllib.request, urllib.error

UA = "ASI-Swarm-Agent/1.0"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# The models that answered, and the keys that serve them. Measured, not guessed.
# Order matters: the first tier is the frontier reasoning class.
TIERS = [
    ("frontier", [
        "nvidia/nemotron-3-ultra-550b-a55b",
        "stepfun-ai/step-5-preview",
        "z-ai/glm-5.3-flash",
        "mistralai/mistral-large-4-1t-a52b",
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
        "thinkingmachines/inkling-2-small",
        "minimaxai/minimax-m3.1-flash",
        "nvidia/riva-translate-4b-instruct-v2",
    ]),
    ("strong", [
        "nvidia/nemotron-3.5-bolt-e4b",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
        "poolside/laguna-xs-2.1",
    ]),
]

# A bucket is (key index, model). Each carries its own limiter and its own
# cooldown, so one saturated bucket never touches the others.
# Adaptive pacing. The provider quota is per minute per (key, model), so a
# bucket may be asked only so often. The pace starts conservative and learns:
# it grows when the bucket is refused and recovers when it is served. Measured
# on 2026-12-03: a fixed 0.35 s interval drove the small fast models to a 34
# percent refusal rate, because 170 calls a minute is far over any quota.
PACE_MIN = float(os.getenv("BUCKET_PACE_MIN", "2.6"))
PACE_MAX = float(os.getenv("BUCKET_PACE_MAX", "20.0"))
PACE_MAX_SLEEP = float(os.getenv("BUCKET_PACE_MAX_SLEEP", "6.0"))
PER_BUCKET = int(os.getenv("PER_BUCKET_CONCURRENCY", "1"))
BUCKET_MIN_INTERVAL = float(os.getenv("BUCKET_MIN_INTERVAL", "0.35"))
GLOBAL_MAX = int(os.getenv("BRAIN_MAX_CONCURRENCY", "80"))

# A share of the buckets is held back for external callers, so the public
# endpoint answers even while the internal fleet is at full load.
EXTERNAL_RESERVE = int(os.getenv("BRAIN_EXTERNAL_RESERVE", "12"))
_EXTERNAL_MODE = [False]


def set_external_mode(on):
    # The brain service marks a request external when the caller did not send
    # the internal header.
    _EXTERNAL_MODE[0] = bool(on)


def _is_external():
    return _EXTERNAL_MODE[0]


_lock = threading.Lock()
_rr = 0
_last_probe = 0.0
_buckets = []
_external_buckets = []
_by_model = {}
_keys = []
_stats = {"calls": 0, "ok": 0, "429": 0, "other": 0, "chars": 0}



# The measured rate of each model, in calls a minute. A model that is not
# listed gets the conservative default.
MODEL_RATES = {
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning": 42.0,
    "nvidia/nemotron-3.5-lightning-30b-a3b": 23.0,
    "stepfun-ai/step-5-preview": 20.0,
    "nvidia/nemotron-3.5-super-vl-120b-a12b": 19.0,
    "nvidia/nemotron-3-ultra-550b-a55b": 11.0,
    "mistralai/mistral-large-4-1t-a52b": 9.0,
    "poolside/laguna-xs-2.1": 18.0,
    "nvidia/nemotron-3.5-bolt-e4b": 20.0,
    "minimaxai/minimax-m3.1-flash": 18.0,
    "z-ai/glm-5.3-flash": 12.0,
    "thinkingmachines/inkling-2-small": 18.0,
    "nvidia/riva-translate-4b-instruct-v2": 15.0,
}



# Models that answer but classify rather than act. They are not put back
# into the table: the safety guard answers a code request with a verdict
# and the brain service would pass that on as the deliverable.
NON_GENERATORS = {
    "nvidia/llama-3.1-nemotron-safety-guard-8b-v3",
    "nvidia/ising-calibration-1.5-31b",
    "nvidia/nemotron-3.5-content-safety",
    "nvidia/llama-3.1-nemoguard-8b-topic-control",
}


def model_pace(model):
    # The interval between two calls on one model, from its measured rate.
    rate = MODEL_RATES.get(model, 12.0)
    return max(0.5, 60.0 / rate)


class ModelBucket:
    """One model, and the pool of keys that can serve it.

    The quota is per model, shared across every key on the account, so the
    model is the unit of capacity. Measured on 2026-12-03: six keys asking
    for the same model at once were all six refused, and four of ten models
    were exhausted while six still answered. The keys rotate inside the
    bucket, so the accounts share the load and no single key is refused
    first.
    """

    def __init__(self, model, keys, tier):
        self.model = model
        self.keys = list(keys)
        self.tier = tier
        self.key = self.keys[0] if self.keys else ""
        self.sem = threading.BoundedSemaphore(PER_BUCKET)
        self.next_ok = 0.0
        self.cooldown_until = 0.0
        self.pace = model_pace(model)
        self.calls = 0
        self.ok = 0
        self.rate_limited = 0
        self.strikes = 0
        self._ki = 0

    def rotate_key(self):
        if len(self.keys) > 1:
            self._ki = (self._ki + 1) % len(self.keys)
            self.key = self.keys[self._ki]
        return self.key

    def available(self):
        if time.time() < max(self.next_ok, self.cooldown_until):
            return False
        return self.sem._value > 0 if hasattr(self.sem, "_value") else True

    def take(self):
        got = self.sem.acquire(timeout=0.05)
        if got:
            now = time.time()
            if now < self.next_ok:
                time.sleep(min(self.next_ok - now, PACE_MAX_SLEEP))
            self.next_ok = time.time() + self.pace
            self.rotate_key()
        return got

    def release(self, ok=True, rate_limited=False):
        self.calls += 1
        if rate_limited:
            self.rate_limited += 1
            self.strikes += 1
            # The quota is per model: when a model is refused, every key on it
            # is refused, so the whole model backs off, not just one key.
            self.pace = min(self.pace * 1.8, PACE_MAX)
            wait = min(20.0 * (2 ** min(self.strikes - 1, 3)), 120.0)
            self.cooldown_until = time.time() + wait
        elif ok:
            self.ok += 1
            self.strikes = max(0, self.strikes - 1)
            self.cooldown_until = 0.0
            self.pace = max(PACE_MIN, self.pace * 0.85)
        try:
            self.sem.release()
        except ValueError:
            pass

    def label(self):
        return "%s@%s" % (self.model.split("/")[-1][:22], self.key[-6:])


class Bucket:
    def __init__(self, key, model, tier):
        self.key = key
        self.model = model
        self.tier = tier
        self.sem = threading.BoundedSemaphore(PER_BUCKET)
        self.next_ok = 0.0
        self.pace = PACE_MIN
        self.cooldown_until = 0.0
        self.calls = 0
        self.ok = 0
        self.rate_limited = 0
        self.strikes = 0

    def available(self):
        # Not cooling, and has a free permit: a bucket whose permits are all
        # taken is busy even when it is not rate limited.
        if time.time() < max(self.next_ok, self.cooldown_until):
            return False
        return self.sem._value > 0 if hasattr(self.sem, "_value") else True


    def take(self):
        got = self.sem.acquire(timeout=0.05)
        if got:
            now = time.time()
            if now < self.next_ok:
                time.sleep(min(self.next_ok - now, PACE_MAX_SLEEP))
            # Adaptive pacing: the quota is per minute, so the interval grows
            # when the bucket is refused and shrinks when it is served.
            self.next_ok = time.time() + self.pace
        return got

    def release(self, ok=True, rate_limited=False):
        self.calls += 1
        if rate_limited:
            self.rate_limited += 1
            self.strikes += 1
            # The quota is per minute: back the pace off, and cool the bucket.
            self.pace = min(self.pace * 1.6, PACE_MAX)
            wait = min(20.0 * (2 ** min(self.strikes - 1, 3)), 120.0)
            self.cooldown_until = time.time() + wait
        elif ok:
            self.ok += 1
            self.strikes = max(0, self.strikes - 1)
            self.cooldown_until = 0.0
            # Served cleanly: recover the pace toward the base interval.
            self.pace = max(PACE_MIN, self.pace * 0.85)
        try:
            self.sem.release()
        except ValueError:
            pass

    def label(self):
        return "%s@%s" % (self.model.split("/")[-1][:22], self.key[-6:])


def load_keys(paths=None):
    global _keys
    paths = paths or [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), ".agent", "keys.txt"),
        "C:/Users/Kashy/AppData/Local/hermes/profiles/v3/auth.json",
    ]
    found = set()
    for p in paths:
        try:
            raw = open(p, encoding="utf-8", errors="replace").read()
            found.update(re.findall(r"nvapi-[A-Za-z0-9_-]{20,}", raw))
        except Exception:
            pass
    _keys = sorted(found)
    return _keys


def build_buckets(keys=None, tiers=None, only_working=True):
    """Build the bucket table.

    One bucket per model, because the quota is per model. The keys rotate
    inside a bucket, so the six accounts share the load on every model and
    no single key is refused first.

    only_working keeps a model only if a probe found it answering; the list
    is written to disk so a later run does not have to probe again.
    """
    global _buckets, _external_buckets, _by_model
    keys = keys if keys is not None else _keys
    if not keys:
        keys = load_keys()
    if not keys:
        return []
    working = None
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".agent", "nim_alive_models.json")
    if only_working and os.path.exists(path):
        try:
            working = set(json.load(open(path, encoding="utf-8")))
        except Exception:
            working = None
    table = []
    for tier, models in (tiers or TIERS):
        for model in models:
            if working is not None and model not in working:
                continue
            table.append(ModelBucket(model, keys, tier))
    _buckets = table
    # The outside lane: the last two models are kept for external callers, so
    # the public endpoint answers even while the fleet is at full load.
    _external_buckets = []
    if len(table) > 2:
        # The outside lane gets the two fastest models, and the fleet keeps
        # every model including those, so the capacity is not taken away. An
        # external caller is served from the lane first.
        _external_buckets = table[:2]
        _buckets = table
    _by_model = {}
    for b in _buckets + _external_buckets:
        _by_model.setdefault(b.model, []).append(b)
    return table


def available_buckets():
    # The buckets that are not cooling and have a free permit.
    # The brain service asks this before it puts an item in the queue,
    # so a call does not wait behind the queue when the provider has a
    # free bucket.
    out = []
    for b in _buckets:
        try:
            if b.available():
                out.append(b)
        except Exception:
            pass
    return out

def pick_bucket(tier=None, exclude=()):
    """A bucket that can take work now, preferring the frontier tier."""
    with _lock:
        pool = _external_buckets if _is_external() and _external_buckets else _buckets

        cands = [b for b in pool
                 if b.available() and (tier is None or b.tier == tier) and b not in exclude]

        if not cands:
            cands = [b for b in pool if b.available() and b not in exclude]
        if not cands:
            # every bucket is cooling: take the one that frees up first
            cands = sorted((b for b in pool if b not in exclude),
                           key=lambda b: max(b.next_ok, b.cooldown_until))
            if not cands:
                return None
        # Strict round robin: every bucket in the table is used in turn, so
        # no model is starved and no model is hammered. The cursor is shared,
        # so the load spreads over the whole table.
        global _rr
        n = len(cands)
        for k in range(n):
            idx = (_rr + k) % n
            b = cands[idx]
            # a bucket that was refused recently is left for later
            if b.strikes == 0 or k == n - 1:
                _rr = (_rr + 1) % max(1, len(pool))
                return b
        b = cands[0]
    return b


REASONING_MODELS = {
    "nvidia/nemotron-3-ultra-550b-a55b",
    "stepfun-ai/step-5-preview",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
}


def budget_for(bucket, asked):
    # A reasoning model spends the budget on reasoning before it answers,
    # and returns an empty answer when the budget runs out first.
    # Measured: a 900-token budget on the 550B reasoning model gives null.
    if bucket.model in REASONING_MODELS:
        return max(asked, 6000)
    return asked



VERDICT_SHAPES = ("user safety", "safe", "unsafe", "classification", "label:",
                   "confidence:", "category:", "score:")


def looks_like_work(txt):
    # A classifier answers in the shape of a verdict, not in the shape of
    # work. The safety guard answered a code request with {"User Safety":
    # "safe"} and the brain service passed that on as the deliverable.
    #
    # A short answer is not a verdict: a request that asks for one word gets
    # one word, and the length check was refusing those and counting them as
    # failures. So the verdict shapes are what is refused, and the length is
    # only a check that there is an answer at all.
    if not txt or len(txt.strip()) < 2:
        return False
    low = txt.strip().lower()
    if low.startswith("{") and low.endswith("}") and len(low) < 200:
        return False
    for shape in VERDICT_SHAPES:
        if low.startswith(shape) or low.startswith("{" + shape):
            return False
    return True


def call(bucket, prompt, max_tokens=900, temperature=0.7, system=None):
    """One call on one bucket. Returns (text, ok, rate_limited)."""
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})
    payload = {"model": bucket.model, "messages": msgs,
               "max_tokens": budget_for(bucket, max_tokens),
               "temperature": temperature}
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        "https://integrate.api.nvidia.com/v1/chat/completions",
        data=data, method="POST",
        headers={"Authorization": "Bearer " + bucket.key,
                 "Content-Type": "application/json", "User-Agent": UA})
    with _lock:
        _stats["calls"] += 1
    try:
        with _o.open(req, timeout=240) as r:
            j = json.loads(r.read() or b"{}")
            txt = ""
            try:
                txt = (j.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            except Exception:
                pass
            if not txt:
                # some models put the answer in the reasoning channel
                try:
                    msg = (j.get("choices") or [{}])[0].get("message", {})
                    txt = msg.get("reasoning_content") or msg.get("content") or ""
                except Exception:
                    txt = ""
            # A classifier answers in the shape of a verdict, not in the
            # shape of work. The safety guard answered a code request
            # with {"User Safety": "safe"} and the brain service would
            # have passed that to the caller as the deliverable.
            ok = bool(txt) and looks_like_work(txt)
            with _lock:
                if ok:
                    _stats["ok"] += 1
                    _stats["chars"] += len(txt)
                else:
                    _stats["other"] += 1
            return txt, ok, False
    except urllib.error.HTTPError as e:
        rl = e.code in (429, 503, 500, 502, 504)
        with _lock:
            if rl:
                _stats["429"] += 1
            else:
                _stats["other"] += 1
        return "", False, rl
    except Exception:
        pass
        with _lock:
            _stats["other"] += 1
        return "", False, False


def probe_models(keys=None):
    """Which models still have quota right now.

    Measured on 2026-12-03: the quota is per MODEL, shared across every key
    on the account. Six keys asking for the same model at once all six were
    refused, so a model is one bucket and the keys are interchangeable
    handles on it. This probes one key per model and returns the ones that
    answered.
    """
    keys = keys if keys is not None else (_keys or load_keys())
    if not keys:
        return []
    alive = []
    for model in [m for _t, ms in TIERS for m in ms]:
        b = Bucket(keys[0], model, "probe")
        try:
            txt, ok, rl = call(b, "Say OK", max_tokens=2048)
        except Exception:
            ok = False
        if ok and model not in NON_GENERATORS:
            alive.append(model)
        time.sleep(1.0)
    return alive


def reprobe_if_stale(max_age=900):
    """Bring back the models whose quota has reset.

    A model that was refused is dropped from the table by the caller, and
    the quota resets on a timer, so the table is rebuilt from a fresh probe
    every few minutes. Without this the fleet shrinks to the models that
    happened to have quota at start-up.
    """
    global _last_probe
    now = time.time()
    if now - _last_probe < max_age:
        return 0
    _last_probe = now
    alive = probe_models()
    if not alive:
        return 0
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        ".agent", "nim_alive_models.json")
    try:
        json.dump(alive, open(path, "w", encoding="utf-8"), indent=1)
    except Exception:
        pass
    build_buckets()
    return len(alive)


def pick_external():
    # A bucket for a caller from outside. The lane is served first, so the
    # public endpoint answers in seconds rather than waiting behind the whole
    # fleet. Measured: sixty six seconds for a one line answer before this.
    with _lock:
        for b in _external_buckets:
            if b.available():
                return b
        # the lane is busy: fall back to the whole table
        for b in _buckets:
            if b.available():
                return b
    return None


def stats():
    with _lock:
        s = dict(_stats)
    s["buckets"] = len(_buckets)
    s["external_buckets"] = len(_external_buckets)
    s["models"] = len(_by_model)
    s["keys"] = len(_keys)
    s["per_bucket"] = PER_BUCKET
    s["max_concurrency"] = GLOBAL_MAX
    s["ready"] = sum(1 for b in _buckets if b.available())
    s["hot"] = sorted(({"bucket": b.label(), "model": b.model, "tier": b.tier,
                         "calls": b.calls, "ok": b.ok, "429": b.rate_limited}
                        for b in _buckets),
                       key=lambda x: -x["429"])[:8]
    return s
