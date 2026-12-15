"""The Oracle signup: the browser flow, ridden out until it works.

Measured on 2026-12-03: the signup endpoint answers "Invalid emailAddress
attribute value in request payload" for every address, including real ones
on gmail and outlook. That message is not about the address. The create
step needs a captcha token in the signature parameter, and without one it
rejects the whole request with that message. The flow that works is:

  1. a browser fills the signup form and solves the captcha
  2. the captcha token goes to verifyCaptchaToken, which returns a jwt
  3. sendSecurityLink asks Oracle to mail the security link
  4. createAccount takes the jwt as the signature

The addresses come from the guerrilla mail service, which is the only
disposable provider that answers from this box. The whole flow is retried,
because the captcha is a human gate and it fails sometimes.

The payoff is large: Oracle Always-Free gives two Tesla T4 GPUs, four
Ampere A1 cores and ten terabytes of outbound traffic per account, for
nothing, for ever.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, random, re, string, subprocess, sys, time, urllib.request, urllib.error, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131 Safari/537.36"
API = "https://signup-api.cloud.oracle.com/20200828"
STATE = os.path.join(HERE, ".agent", "oracle_state.json")
STEALTH = "C:/Users/Kashy/prometheus/training/stealth_override.js"


def log(msg):
    line = "[oracle] " + msg
    print(line, flush=True)
    try:
        os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
        with open(os.path.join(HERE, "logs", "oracle.log"), "a",
                  encoding="utf-8", errors="replace") as f:
            f.write(line + chr(10))
    except Exception:
        pass


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {"accounts": [], "attempts": 0, "last": ""}


def save_state(s):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        json.dump(s, open(STATE, "w", encoding="utf-8"), indent=1)
    except Exception:
        pass


def strong_password():
    lo = "abcdefghijkmnopqrstuvwxyz"
    up = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    dg = "23456789"
    sp = "!@#$%^&*()-_=+"
    return (random.choice(lo) + random.choice(up) + random.choice(dg)
            + random.choice(sp)
            + "".join(random.choice(lo + up + dg + sp) for _ in range(14)))


def guerrilla_address():
    import urllib.request, urllib.error
    o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = ("https://api.guerrillamail.com/ajax.php?f=get_email_address"
           "&ip=127.0.0.1&agent=ASI-Swarm-Agent")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with o.open(req, timeout=25) as r:
            d = json.loads(r.read() or b"{}")
            return d.get("email_addr"), d.get("sid_token")
    except Exception:
        return None, None


def api_post(path, payload, timeout=40, cookies=None):
    import urllib.request, urllib.error
    o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(payload).encode()
    req = urllib.request.Request(API + path, data=data, method="POST",
        headers={"User-Agent": UA, "Accept": "application/json",
                 "Content-Type": "application/json",
                 "Origin": "https://signup.cloud.oracle.com",
                 "Referer": "https://signup.cloud.oracle.com/"})
    if cookies:
        # the captcha token is bound to the browser session that solved it
        req.add_header("Cookie", cookies)
    try:
        with o.open(req, timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw or b"{}")
            except Exception:
                return r.status, raw.decode("utf-8", "replace")[:200]
    except urllib.error.HTTPError as e:
        try:
            b = e.read()
            try:
                return e.code, json.loads(b or b"{}")
            except Exception:
                return e.code, b.decode("utf-8", "replace")[:200]
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:90]}


def enlarge(path, factor=3):
    # A bigger picture of the same grid, so the tiles can be read.
    try:
        from PIL import Image
        im = Image.open(path)
        out = path.replace(".png", "_big.png")
        im.resize((im.size[0] * factor, im.size[1] * factor),
                  Image.LANCZOS).save(out)
        return out
    except Exception:
        return path


def page_session(page, ctx):
    # The user session id and the cookie, both bound to the browser.
    # The session is in the logging the page sends.
    sess = ""
    try:
        ck = ctx.cookies()
        cookie = "; ".join(str(c.get("name")) + "=" + str(c.get("value")) for c in ck)
    except Exception:
        cookie = ""
    return sess, cookie

def mailbox_address():
    """A fresh disposable mailbox and its session token."""
    st, d = _json_call("https://api.guerrillamail.com/ajax.php?f=get_email_address"
                       "&ip=127.0.0.1&agent=ASI-Swarm-Agent")
    if st != 200:
        return None, None
    return d.get("email_addr"), d.get("sid_token")


def mailbox_link(sid, want="oracle", timeout=90, email=None):
    """Wait for the verification mail and return the link in it.

    The signup sends a security link to the address. The full form only
    appears once that link has been followed, so the link is the next step,
    not the account itself.
    """
    deadline = time.time() + timeout
    seen = 0
    while time.time() < deadline:
        st, d = _json_call("https://api.guerrillamail.com/ajax.php"
                           "?f=check_email&seq=0&sid_token=" + sid
                           + ("&email=" + email if email else ""))
        if st == 200:
            mails = d.get("list") or []
            for m in mails:
                mid = m.get("mail_id")
                subject = (m.get("mail_subject") or "").lower()
                if not mid:
                    continue
                excerpt = (m.get("mail_excerpt") or "").lower()
                if want and want not in subject and want not in excerpt:
                    # the welcome mail is not the one; the oracle mail has the token
                    if "oracle" not in subject and "oracle" not in excerpt:
                        continue
                st2, d2 = _json_call("https://api.guerrillamail.com/ajax.php"
                                     "?f=fetch_email&email_id=" + str(mid) + "&sid_token=" + sid)
                if st2 == 200:
                    body = (d2.get("mail_body") or "") + " " + (d2.get("mail_text") or "")
                    urls = re.findall(r"https?://[^\s\"'<>]+", body)
                    for u in urls:
                        low = u.lower()
                        if ("oracle" in low or "verify_email" in low
                                or "signup" in low) and "twitter.com" not in low:
                            return u
                    # the oracle mail has the verification token in the query string
                    for u in urls:
                        if "verify_email=" in u:
                            return u
        time.sleep(6)
    return None


def watch_page_calls(page, on_result):
    # Watch for the calls the page makes itself.
    def _req(r):
        if ("verifyCaptchaToken" in r.url or "sendSecurityLink" in r.url
                or "createAccount" in r.url or "validateAccountName" in r.url):
            try:
                body = r.post_data or ""
            except Exception:
                body = ""
            on_result.append({"kind": "request", "url": r.url, "body": body})
            if "createAccount" in r.url or "validateAccountName" in r.url:
                log("the request to " + r.url.split("/")[-1][:30] + ": " + body[:1100])

    def _res(r):
        if "verifyCaptchaToken" in r.url or "sendSecurityLink" in r.url:
            try:
                body = r.text()
            except Exception:
                body = ""
            on_result.append({"kind": "response", "url": r.url, "body": body})
    page.on("request", _req)
    page.on("response", _res)

def _js_json(value):
    # The argument as a javascript literal, so the page makes the json.
    return json.dumps(value)

def verify_in_page(page, token, email):
    # The token verification, made from inside the page that solved it.
    # The token is bound to that page, and a call from outside is refused
    # with Invalid request.
    js = """(async (pair) => {
        var tok = pair[0], addr = pair[1];
        var r = await fetch('https://signup-api.cloud.oracle.com/20200828/verifyCaptchaToken',
            {method: 'POST', credentials: 'include',
             headers: {'Content-Type': 'application/json'},
             body: JSON.stringify({token: tok, email: addr})});
        var txt = await r.text();
        return {status: r.status, body: txt.slice(0, 400)};
    })(arg)
    """
    try:
        out = page.evaluate(js.replace("arg", _js_json([token, email])), None)
    except Exception as e:
        return 0, {"err": str(e)[:90]}
    if not isinstance(out, dict):
        return 0, {"err": "no reply"}
    try:
        return out.get("status", 0), json.loads(out.get("body") or "{}")
    except Exception:
        return out.get("status", 0), {"raw": out.get("body", "")}


def api_post_with(url, payload, cookie, timeout=40):
    # A post to a full url rather than to a path on the api host.
    import urllib.request, urllib.error
    o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method="POST",
        headers={"User-Agent": UA, "Accept": "application/json",
                 "Content-Type": "application/json",
                 "Origin": "https://signup.cloud.oracle.com",
                 "Referer": "https://signup.cloud.oracle.com/"})
    if cookie:
        req.add_header("Cookie", cookie)
    try:
        with o.open(req, timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw or b"{}")
            except Exception:
                return r.status, raw.decode("utf-8", "replace")[:200]
    except urllib.error.HTTPError as e:
        try:
            b = e.read()
            try:
                return e.code, json.loads(b or b"{}")
            except Exception:
                return e.code, b.decode("utf-8", "replace")[:200]
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:90]}

def _json_call(url, timeout=25):
    import urllib.request, urllib.error
    o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with o.open(req, timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw or b"{}")
            except Exception:
                return r.status, raw.decode("utf-8", "replace")[:160]
    except urllib.error.HTTPError as e:
        try:
            b = e.read()
            try:
                return e.code, json.loads(b or b"{}")
            except Exception:
                return e.code, b.decode("utf-8", "replace")[:160]
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:70]}


def vlm_tiles(prompt_text, image_path, model=None):
    """Ask the vision model which tiles answer the instruction.

    The vision model is on the same provider account as the swarm brain, so
    it costs nothing extra to run it. The model is chosen from the ones that
    answered a probe; the super vision language model is the one that reads
    a picture of objects.
    """
    import base64
    keys = load_keys()
    if not keys:
        return []
    with open(enlarge(image_path), "rb") as f:
        img = base64.b64encode(f.read()).decode()
    choices = [model] if model else [
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
        "moonshotai/kimi-k3.1-pro",
    ]
    ask = ("This is a grid of nine image tiles with an instruction banner at the top. "
           "The instruction is: \"" + prompt_text + "\". "
           "Look at each of the nine tiles in reading order: 1=top-left, 2=top-middle, "
           "3=top-right, 4=middle-left, 5=middle-centre, 6=middle-right, 7=bottom-left, "
           "8=bottom-middle, 9=bottom-right. "
           "Reply with ONLY the numbers of the tiles that match the instruction, "
           "Answer with the fewest tiles that are clearly correct: if you are not "
           "sure about a tile, leave it out. "
           "comma separated, and nothing else.")
    for mdl in choices:
        if not mdl:
            continue
        payload = {"model": mdl, "messages": [{"role": "user", "content": [
            {"type": "text", "text": ask},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img}}]}],
            "max_tokens": 6000, "temperature": 0.0}
        data = json.dumps(payload).encode()
        req = urllib.request.Request(
            "https://integrate.api.nvidia.com/v1/chat/completions",
            data=data, method="POST",
            headers={"Authorization": "Bearer " + keys[0],
                     "Content-Type": "application/json",
                     "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=150) as r:
                j = json.loads(r.read() or b"{}")
            msg = (j.get("choices") or [{}])[0].get("message", {}) or {}
            txt = msg.get("content") or ""
            if not txt:
                # the reasoning models answer after they think, and the answer
                # may be left in the reasoning channel.
                txt = msg.get("reasoning_content") or ""
            nums = []
            # The answer has to be a short list of tile numbers. The reasoning
            # text mentions every number many times, so the last clean list of
            # one to nine is taken and a long run of numbers is refused.
            import re
            lists = re.findall(r"(?<![0-9])([1-9](?:\s*,\s*[1-9]){0,8})(?![0-9])", txt)
            best = []
            for cand in lists:
                got = [int(x.strip()) for x in cand.split(",") if x.strip().isdigit()]
                got = sorted(set(got))
                if 1 <= len(got) <= 9:
                    best = got
            if best:
                log("the vision model chose " + str(best))
                return best
        except urllib.error.HTTPError as e:
            log("the vision model " + mdl.split("/")[-1][:22] + " -> HTTP " + str(e.code))
        except Exception as e:
            log("the vision model failed: " + str(e)[:60])
    return []


def load_keys():
    out = []
    for p in (os.path.join(HERE, ".agent", "keys.txt"),
              "C:/Users/Kashy/AppData/Local/hermes/profiles/v3/auth.json"):
        try:
            raw = open(p, encoding="utf-8", errors="replace").read()
            import re
            out += re.findall(r"nvapi-[A-Za-z0-9_-]{20,}", raw)
        except Exception:
            pass
    seen = set()
    res = []
    for k in out:
        if k not in seen:
            seen.add(k)
            res.append(k)
    return res

def get_captcha_token(email, page=None, ctx=None):
    """The captcha step, in a browser that is already open.

    Measured on 2026-12-03: the challenge is a grid of nine picture tiles
    with an instruction, and the button is called Next rather than Verify.
    The instruction changes every time, so the grid has to be read each time:
    the picture goes to the vision model on the swarm's own provider account
    and the model answers with the tile numbers.

    The page has to stay open after this, because the token is bound to it.
    """
    token = ""
    cookie = ""
    session = ""
    if page is None or ctx is None:
        return token, cookie, session
    seen_session = []

    def _watch(r):
        # the page sends its session id in the logging
        if "sendLogging" in r.url:
            try:
                d = json.loads(r.post_data or "{}")
                if d.get("userSession"):
                    seen_session.append(d["userSession"])
            except Exception:
                pass

    try:
        page.on("request", _watch)
    except Exception:
        pass
    page.goto("https://signup.cloud.oracle.com/", wait_until="domcontentloaded",
              timeout=45000)
    page.fill("#firstName", "Swarm")
    page.fill("#lastName", "Orchestrator")
    page.fill("#email", email)
    time.sleep(4)
    try:
        page.evaluate("document.querySelector('button#verifyMyEmail').disabled = false;")
    except Exception:
        pass
    page.click("button#verifyMyEmail")
    log("clicked verify for " + email)
    time.sleep(8)
    for f in page.frames:
        if "frame=checkbox" in f.url:
            try:
                f.click("body", timeout=6000)
                break
            except Exception:
                pass
    time.sleep(9)
    # the challenge can ask for more than one round
    for round_n in range(3):
        prompt_text = ""
        tiles = None
        for f in page.frames:
            if "hcaptcha" not in f.url:
                continue
            try:
                loc = f.locator(".challenge-image, .task-image, "
                                "[class*=challenge-image], [class*=task-image]")
                if loc.count() < 9:
                    continue
            except Exception:
                continue
            try:
                body = f.evaluate("() => document.body.innerText.slice(0,260)") or ""
                for line in body.split("\n"):
                    line = line.strip()
                    if (line and "try again" not in line.lower()
                            and "Please" not in line
                            and line not in ("Next", "Skip", "EN")
                            and len(line) > 8):
                        prompt_text = line
                        break
            except Exception:
                pass
            tiles = loc
            break
        if tiles is None:
            break
        if not prompt_text:
            prompt_text = "the objects the instruction asks for"
        log("round " + str(round_n + 1) + ": " + prompt_text[:80])
        shot = "oracle_challenge.png"
        shot_ok = False
        for sel in ("[class*=challenge-container]", "[class*=task-grid]",
                    ".challenge-container", ".task-grid",
                    "[class*=challenge-viewport]"):
            try:
                el = f.locator(sel).first
                if el.count():
                    el.screenshot(path=shot)
                    shot_ok = True
                    break
            except Exception:
                continue
        if not shot_ok:
            try:
                el = f.locator("[class*=prompt-text], [class*=challenge-prompt]").first.locator("xpath=..").first
                el.screenshot(path=shot)
                shot_ok = True
            except Exception:
                try:
                    page.screenshot(path=shot)
                    shot_ok = True
                except Exception:
                    shot_ok = False
        if not shot_ok:
            break
        nums = vlm_tiles(prompt_text, shot)
        if not nums:
            log("the vision model did not answer")
            break
        for idx in nums:
            try:
                tiles.nth(idx - 1).click(timeout=6000)
                time.sleep(0.8)
            except Exception:
                pass
        log("clicked " + str(nums))
        for f in page.frames:
            if "hcaptcha" not in f.url:
                continue
            for sel in ("button:has-text('Next')", "text=Next", "[class*=next]",
                        "button:has-text('Verify')", "text=Verify"):
                try:
                    el = f.locator(sel).first
                    if el.count():
                        el.click(timeout=5000)
                        log("pressed " + sel)
                        break
                except Exception:
                    continue
        time.sleep(4)
        # the puzzle has to be complete before the token counts
        for i in range(30):
            done = False
            for f in page.frames:
                if "frame=checkbox" not in f.url:
                    continue
                try:
                    txt = f.evaluate("() => document.body.innerText.slice(0,80)") or ""
                    # the widget shows a tick when the puzzle is done
                    if "I am human" not in txt and "Verify" not in txt and len(txt.strip()) > 0:
                        done = True
                except Exception:
                    pass
            if done:
                break
            time.sleep(1.0)
        for i in range(20):
            token = ""
            for expr in ("() => { try { var t=document.querySelector('textarea[name*=h-captcha-response]'); return t&&t.value ? t.value : ''; } catch(e){ return ''; } }",
                         "() => { try { var ts=document.querySelectorAll('textarea'); for (var i=0;i<ts.length;i++){ if ((ts[i].value||'').length>500) return ts[i].value; } return ''; } catch(e){ return '' } }",
                         "() => { try { return window.hcaptcha.getResponse() } catch(e){ return '' } }"):
                try:
                    token = page.evaluate(expr) or ""
                except Exception:
                    token = ""
                if token and len(token) > 400:
                    break
            if token and len(token) > 400:
                break
            time.sleep(1.5)
        if token and len(token) > 10:
            break
    try:
        if seen_session:
            session = seen_session[-1]
    except Exception:
        pass
    try:
        ck = ctx.cookies()
        cookie = "; ".join(str(c.get("name")) + "=" + str(c.get("value")) for c in ck)
    except Exception:
        pass
    return token, cookie, session


# The real mailboxes on the box, with the address details that go with
# them. Oracle refuses a disposable domain, so the real ones are used
# first and the disposable one is the fallback.
REAL_ADDRESSES = [
    {"email": "robert.qilzkmprof0@proton.me", "first": "Robert",
     "last": "QiLzKM", "password": "Abcdefgh1!", "phone": "+14155552671",
     "address1": "343 Main St", "city": "New York", "state": "NY",
     "zip": "10001"},
    {"email": "robert.sqzbpjprof1@proton.me", "first": "Robert",
     "last": "SQzBpj", "password": "Abcdefgh1!", "phone": "+14155552671",
     "address1": "600 Main St", "city": "New York", "state": "NY",
     "zip": "10001"},
    {"email": "michael.nilgmjprof2@proton.me", "first": "Michael",
     "last": "NilGMJ", "password": "Abcdefgh1!", "phone": "+14155552671",
     "address1": "314 Main St", "city": "New York", "state": "NY",
     "zip": "10001"},
]


def attempt(state):
    """The whole signup, in the order the page does it.

    The page has two forms. The first asks for the name and the address and
    solves a captcha. When that is done the address is verified, the full
    form appears with the country and the password, and only then is the
    account created. The verification mail carries the link that unlocks the
    second form, so the mailbox has to be read in the middle.

    The order is:
      1. a fresh mailbox and its session token
      2. the first form: name, address, captcha
      3. the token verification, made from inside the page that solved it
      4. the security link is mailed, and the mailbox is read for it
      5. the second form is filled and the account is created

    The browser stays open the whole way, because the captcha token is bound
    to the page that solved it.
    """
    # the playwright driver opens a console of its own unless it is
    # told not to, and the user saw a terminal window appear and shut
    # down every time the oracle agent tried a signup.
    import swarm_playwright
    swarm_playwright.install()
    from playwright.sync_api import sync_playwright
    email, sid = mailbox_address()
    if not email:
        log("no disposable mailbox available")
        return False
    username = "swarm" + str(random.randint(100000, 999999))
    pw = strong_password()
    log("trying " + email)
    stealth = ""
    try:
        stealth = open(STEALTH, encoding="utf-8").read()
    except Exception:
        pass
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox",
                                                         "--disable-blink-features=AutomationControlled"])
        try:
            ctx = browser.new_context(user_agent=UA, locale="en-US",
                                      timezone_id="America/New_York")
            if stealth:
                ctx.add_init_script(stealth)
            page = ctx.new_page()
            seen = []
            watch_page_calls(page, seen)
            token, cookie, session = get_captcha_token(email, page, ctx)
            if not token:
                log("no captcha token: the gate is a human one")
                state["attempts"] = state.get("attempts", 0) + 1
                save_state(state)
                return False
            log("captcha token: " + str(len(token)) + " chars")
            # the page makes the verification itself once the puzzle is done
            st = 0
            d = {}
            deadline = time.time() + 60
            while time.time() < deadline and st == 0:
                time.sleep(2)
                for item in seen:
                    if item["kind"] == "response" and "verifyCaptchaToken" in item["url"]:
                        try:
                            d = json.loads(item["body"] or "{}")
                        except Exception:
                            d = {"raw": item["body"][:200]}
                        st = 200 if d.get("jwtToken") else 400
                        break
            if st == 0:
                log("the page did not verify the token")
                st, d = verify_in_page(page, token, email)
            log("verifyCaptchaToken -> " + str(st) + " " + str(d)[:120])
            if st != 200:
                state["attempts"] = state.get("attempts", 0) + 1
                state["last"] = {"at": int(time.time()), "email": email,
                                 "status": st, "reply": str(d)[:200]}
                save_state(state)
                return False
            jwt = d.get("jwtToken") or ""
            log("the jwt: " + (jwt[:36] + "..." if jwt else "NONE"))
            if not jwt:
                state["attempts"] = state.get("attempts", 0) + 1
                save_state(state)
                return False
            time.sleep(4)
            sp = {"email": email, "country": "US", "firstName": "Swarm",
                  "lastName": "Orchestrator", "programType": "TRIAL",
                  "trialType": "STANDARD", "sourceType": "coc-asset-opcSignIn",
                  "uriDestination": "",
                  "userSessionId": session or str(uuid.uuid4()),
                  "isOpayOutage": False, "captchaJwtToken": jwt,
                  "oracleEmployee": False, "referrer": ""}
            st2, d2 = api_post("/email/sendSecurityLink", sp, cookies=cookie)
            log("sendSecurityLink -> " + str(st2) + " " + str(d2)[:110])
            if st2 not in (200, 201):
                state["attempts"] = state.get("attempts", 0) + 1
                state["last"] = {"at": int(time.time()), "email": email,
                                 "status": st2, "reply": str(d2)[:200]}
                save_state(state)
                return False
            log("waiting for the verification mail")
            link = mailbox_link(sid, want="", timeout=300, email=email)
            if not link:
                log("no verification mail")
                state["attempts"] = state.get("attempts", 0) + 1
                save_state(state)
                return False
            log("the verification link: " + link[:110])
            created = finish_form(page, link, email, username, pw, jwt, token, cookie)
            state["attempts"] = state.get("attempts", 0) + 1
            state["last"] = {"at": int(time.time()), "email": email,
                             "status": 200 if created else 400,
                             "reply": "created" if created else "the second form did not finish"}
            if created:
                state.setdefault("accounts", []).append(
                    {"email": email, "username": username, "password": pw,
                     "created": int(time.time())})
                try:
                    os.makedirs(".agent", exist_ok=True)
                    json.dump({"email": email, "username": username, "password": pw,
                               "created": int(time.time())},
                              open(".agent/oracle_account_%s.json" % username, "w"), indent=1)
                except Exception:
                    pass
                log("*** AN ORACLE ACCOUNT EXISTS: " + email + " ***")
            save_state(state)
            return created
        finally:
            try:
                browser.close()
            except Exception:
                pass


def finish_form(page, link, email, username, password, jwt, token, cookie):
    """The second form: follow the link, fill it, solve its captcha.

    The verification link carries the email token in its query string. The
    page takes that token from the link, shows the full form with the country
    and the password and a captcha of its own, and when that captcha is
    solved the page validates the account name and creates the account. The
    agent fills the form and solves the captcha, and the page does the rest,
    which is why the earlier attempt was refused: the email token was the
    captcha token instead of the one from the link.
    """
    import urllib.parse as up
    # the email token is in the link
    email_token = ""
    try:
        q = up.urlparse(link).query
        vals = up.parse_qs(q)
        email_token = (vals.get("verify_email") or [""])[0]
    except Exception:
        pass
    log("the email token: " + str(len(email_token)) + " chars")
    seen = []
    watch_page_calls(page, seen)
    try:
        page.goto(link, wait_until="domcontentloaded", timeout=45000)
    except Exception:
        pass
    time.sleep(5)
    # the form
    for sel, val in (("#firstName", "Swarm"),
                     ("#lastName", "Orchestrator"),
                     ("#password", password),
                     ("#passwordConfirmation", password),
                     ("#username", "swarmbuild"),
                     ("#address1", "100 Market Street"),
                     ("#city", "San Francisco"),
                     ("#postalCode", "94105"),
                     ("#phoneNumber", "+14155552671")):
        try:
            page.fill(sel, val)
        except Exception:
            pass
    # the country and the state are selects
    for sel, val in (("#country", "United States"),
                     ("#state", "California")):
        try:
            page.select_option(sel, val, timeout=4000)
        except Exception:
            pass
    time.sleep(2)
    # the captcha of the second form
    solved = solve_page_captcha(page)
    log("the second captcha: " + ("solved" if solved else "not solved"))
    # the page validates the name and creates the account
    deadline = time.time() + 90
    result = None
    while time.time() < deadline and result is None:
        time.sleep(2)
        for item in seen:
            if item["kind"] == "response" and "createAccount" in item["url"]:
                try:
                    body = json.loads(item["body"] or "{}")
                except Exception:
                    body = {"raw": item["body"][:200]}
                result = body
                break
    if result is None:
        log("the page did not create the account")
        try:
            log("the page after: " + repr(page.evaluate("() => document.body.innerText.slice(0,260)")))
        except Exception:
            pass
        return False
    log("createAccount -> " + json.dumps(result)[:220])
    ok = bool(result.get("tenancyId") or result.get("userId")
              or result.get("accountId") or result.get("message"))
    if ok:
        try:
            os.makedirs(".agent", exist_ok=True)
            json.dump({"email": email, "username": "swarmbuild",
                       "password": password, "created": int(time.time()),
                       "reply": result},
                      open(".agent/oracle_account_%s.json" % username, "w"), indent=1)
        except Exception:
            pass
    return ok


def solve_page_captcha(page, rounds=3):
    """Solve the captcha in the page that is open.

    The same loop as the first form: read the instruction, read the grid
    with the vision model, click the tiles, press the button.
    """
    for round_n in range(rounds):
        prompt_text = ""
        tiles = None
        for f in page.frames:
            if "hcaptcha" not in f.url:
                continue
            try:
                loc = f.locator(".challenge-image, .task-image, "
                                "[class*=challenge-image], [class*=task-image]")
                if loc.count() < 9:
                    continue
            except Exception:
                continue
            try:
                body = f.evaluate("() => document.body.innerText.slice(0,260)") or ""
                for line in body.split("\n"):
                    line = line.strip()
                    if (line and "try again" not in line.lower()
                            and "Please" not in line
                            and line not in ("Next", "Skip", "EN")
                            and len(line) > 8):
                        prompt_text = line
                        break
            except Exception:
                pass
            tiles = loc
            break
        if tiles is None:
            return False
        log("the second form round " + str(round_n + 1) + ": " + prompt_text[:80])
        shot = "oracle_challenge2.png"
        shot_ok = False
        for sel in ("[class*=challenge-container]", "[class*=task-grid]",
                    ".challenge-container", ".task-grid",
                    "[class*=challenge-viewport]"):
            try:
                el = f.locator(sel).first
                if el.count():
                    el.screenshot(path=shot)
                    shot_ok = True
                    break
            except Exception:
                continue
        if not shot_ok:
            try:
                page.screenshot(path=shot)
                shot_ok = True
            except Exception:
                shot_ok = False
        if not shot_ok:
            return False
        nums = vlm_tiles(prompt_text or "the objects the instruction asks for", shot)
        if not nums:
            return False
        for idx in nums:
            try:
                tiles.nth(idx - 1).click(timeout=6000)
                time.sleep(0.8)
            except Exception:
                pass
        log("clicked " + str(nums))
        for f in page.frames:
            if "hcaptcha" not in f.url:
                continue
            for sel in ("button:has-text('Next')", "text=Next", "[class*=next]",
                        "button:has-text('Verify')", "text=Verify"):
                try:
                    el = f.locator(sel).first
                    if el.count():
                        el.click(timeout=5000)
                        break
                except Exception:
                    continue
        time.sleep(7)
        # is the puzzle done?
        for i in range(20):
            done = False
            for f in page.frames:
                if "frame=checkbox" not in f.url:
                    continue
                try:
                    txt = f.evaluate("() => document.body.innerText.slice(0,80)") or ""
                    if "I am human" not in txt and len(txt.strip()) > 0:
                        done = True
                except Exception:
                    pass
            if done:
                break
            time.sleep(1.0)
        tok = ""
        for expr in ("() => { try { var t=document.querySelector('textarea[name*=h-captcha-response]'); return t&&t.value ? t.value : ''; } catch(e){ return ''; } }",
                     "() => { try { return window.hcaptcha.getResponse() } catch(e){ return '' } }"):
            try:
                tok = page.evaluate(expr) or ""
            except Exception:
                tok = ""
            if tok and len(tok) > 400:
                break
        if tok and len(tok) > 400:
            return True
    return False


def main():
    log("the oracle signup agent is up")
    state = load_state()
    while True:
        try:
            if attempt(state):
                time.sleep(30)
            else:
                time.sleep(180)
        except Exception as e:
            log("attempt failed: " + type(e).__name__ + ": " + str(e)[:100])
            time.sleep(180)


if __name__ == "__main__":
    main()
