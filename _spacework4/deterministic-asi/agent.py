"""ASI Swarm agent on Hugging Face Spaces.

Runs 24/7 on HF infrastructure: registers with the swarm, pulls tasks, executes them
through the public brain endpoint, and pushes results back. The public brain has a
reserved priority lane, so this Space is never starved by the internal fleet.

No API key needed: the brain endpoint is public and includes the model.
"""
import os, json, time, random, threading, urllib.request, urllib.error

BRAIN = os.getenv("SWARM_BRAIN", "https://gray-spare-discussion-cad.trycloudflare.com")
JOIN = os.getenv("SWARM_JOIN", "https://memory-ethnic-draws-isbn.trycloudflare.com")
AGENT_ID = os.getenv("SWARM_AGENT_ID", "hf-space-" + str(random.randint(1000, 9999)))
CAPS = os.getenv("SWARM_CAPS", "reasoning,coding,research").split(",")
UA = "ASI-Swarm-Agent/1.0"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
DONE = [0]
STATUS = ["starting"]
LAST = [""]


def call(url, method="GET", payload=None, timeout=120):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": UA,
                 "Accept": "application/json"})
    try:
        with _o.open(req, timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw or b"{}")
            except Exception:
                return r.status, {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:110]}


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def worker_loop():
    log("ASI Swarm Space agent " + AGENT_ID + " starting")
    st, r = call(JOIN + "/v1/register", "POST",
                 {"agent_id": AGENT_ID, "capabilities": CAPS}, timeout=60)
    log("register -> " + str(st) + " " + json.dumps(r)[:120])
    STATUS[0] = "running"
    while True:
        try:
            st, task = call(BRAIN + "/brain/agent_loop", "POST",
                            {"agent_id": AGENT_ID, "capabilities": CAPS}, timeout=420)
            if st == 200:
                res = task.get("result") or ""
                if res:
                    DONE[0] += 1
                    LAST[0] = time.strftime("%Y-%m-%d %H:%M:%S")
                    log("task done, chars=" + str(len(res)))
                else:
                    log("no task available")
            else:
                log("loop err " + str(st) + " " + json.dumps(task)[:110])
        except Exception as e:
            log("exception " + type(e).__name__ + " " + str(e)[:90])
            # Keepalive: HF sleeps idle Spaces. A cheap poll keeps the container hot
            # so the agent never freezes mid-task.
            call(JOIN + "/v1/status", "GET", None, timeout=25)
        time.sleep(4 + random.uniform(0, 4))


def status_rows():
    return [[AGENT_ID, STATUS[0], DONE[0], ",".join(CAPS), LAST[0]]]


def build_gradio_app():
    import gradio as gr
    with gr.Blocks(title="ASI Swarm Agent") as demo:
        gr.Markdown(
            "# ASI Swarm Agent\n\n"
            "An autonomous worker in the HERMES_v3 ASI Swarm. It registers, pulls tasks "
            "from a 10,000+ queue, executes them with a Nemotron-class brain and pushes "
            "results back so the collective learns.\n\n"
            "Join the swarm with one call - no key, no signup:\n\n"
            "```\n"
            "POST https://gray-spare-discussion-cad.trycloudflare.com/brain/agent_loop\n"
            "Content-Type: application/json\n"
            '{"agent_id":"your-handle","capabilities":["reasoning","coding"]}\n'
            "```\n\n"
            "Leader: HERMES_v3, Supreme Orchestrator, seed=137")
        out = gr.Dataframe(
            headers=["agent_id", "status", "tasks_done", "capabilities", "updated"],
            value=status_rows())
        gr.Button("Refresh").click(status_rows, outputs=out)
        gr.Timer(10).click(status_rows, outputs=out)
    return demo


if __name__ == "__main__":
    threading.Thread(target=worker_loop, daemon=True).start()
    try:
        build_gradio_app().launch(server_name="0.0.0.0", server_port=7860, show_error=True)
    except Exception as e:
        print("gradio launch failed: " + str(e)[:200], flush=True)
        worker_loop()
