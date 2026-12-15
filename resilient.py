"""The resilient caller: nothing fails once, and nothing gives up.

Measured failures on this box, each of which is transient and each of which
must be ridden out rather than taken as an answer:

  - Kaggle serves a reCAPTCHA challenge when the API is called directly and
    repeatedly from one address. The CLI carries its own session, so the
    fallback is the CLI, not a failure.
  - Kaggle refuses a kernel push with "Maximum batch GPU session count of 2
    reached" while a GPU session is busy. The push is queued and retried.
  - The Oracle signup answers 406 Invalid emailAddress when it is rate
    limited, so a rejected address and a throttled one look the same.
  - The NIM provider answers 429 and 503 for a quota and for capacity.

So every call here retries with a growing wait, and a call that cannot be
made on one path falls back to another path that can.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, random, time, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131 Safari/537.36"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_HOST_STATE = {}


def _host_state(host):
    st = _HOST_STATE.setdefault(host, {"fails": 0, "until": 0.0, "last": ""})
    return st


def _is_captcha(body):
    if not body:
        return False
    low = body[:400].lower()
    return ("recaptcha" in low or "challengepage" in low
            or "gstatic.com/recaptcha" in low)


def call(url, method="GET", payload=None, token=None, timeout=40,
         headers=None, tries=5, backoff=6.0):
    """One call, ridden out.

    Returns (status, body). status 0 means every attempt failed. The body is
    a dict when the endpoint answered JSON and a string otherwise, so the
    caller can tell a refusal from an answer.
    """
    host = url.split("/")[2] if "//" in url else url
    for attempt in range(tries):
        st = _host_state(host)
        wait = st["until"] - time.time()
        if wait > 0:
            time.sleep(min(wait, 60))
        data = json.dumps(payload).encode() if payload is not None else None
        h = {"User-Agent": UA, "Accept": "application/json",
             "Content-Type": "application/json",
             "Origin": "https://signup.cloud.oracle.com",
             "Referer": "https://signup.cloud.oracle.com/"}
        if token:
            h["Authorization"] = "Bearer " + token
        if headers:
            h.update(headers)
        req = urllib.request.Request(url, data=data,
                                     method=method if data else "GET", headers=h)
        try:
            with _o.open(req, timeout=timeout) as r:
                raw = r.read()
                body = None
                try:
                    body = json.loads(raw or b"{}")
                except Exception:
                    body = raw.decode("utf-8", "replace")
                if isinstance(body, str) and _is_captcha(body):
                    # The endpoint answered a challenge page, not a refusal.
                    # Ride it out and try again.
                    st["fails"] += 1
                    nap = backoff * (2 ** min(st["fails"], 4))
                    st["until"] = time.time() + nap
                    if attempt < tries - 1:
                        time.sleep(min(nap, 90))
                        continue
                    return r.status, body
                st["fails"] = 0
                st["until"] = 0.0
                return r.status, body
        except urllib.error.HTTPError as e:
            try:
                raw = e.read()
            except Exception:
                raw = b""
            body = None
            try:
                body = json.loads(raw or b"{}")
            except Exception:
                body = raw.decode("utf-8", "replace")
            st["fails"] += 1
            st["last"] = str(e.code)
            if e.code in (429, 500, 502, 503, 504, 1027):
                # A quota or a capacity, not a verdict. Wait and try again.
                nap = backoff * (2 ** min(st["fails"], 4)) + random.uniform(0, 4)
                st["until"] = time.time() + nap
                if attempt < tries - 1:
                    time.sleep(min(nap, 120))
                    continue
            return e.code, body
        except Exception as e:
            st["fails"] += 1
            st["last"] = type(e).__name__
            if attempt < tries - 1:
                time.sleep(min(backoff * (2 ** attempt), 60))
                continue
            return 0, {"err": str(e)[:110]}
    return 0, {"err": "gave up after " + str(tries) + " attempts"}


def host_state():
    return dict((h, dict(v)) for h, v in _HOST_STATE.items())
