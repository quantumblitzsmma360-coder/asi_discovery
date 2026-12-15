"""Evaluate the Kaggle-trained models (full fine-tunes) on held-out benchmark samples."""
import json, os, sys, glob, torch
from transformers import AutoTokenizer, AutoModelForCausalLM

root = sys.argv[1] if len(sys.argv) > 1 else "kaggle_out"
out = {}
tok = AutoTokenizer.from_pretrained("gpt2")
tok.pad_token = tok.eos_token

models = sorted(glob.glob(os.path.join(root, "adapter-*")) + glob.glob(os.path.join(root, "out-*")))
print("models found:", models, flush=True)

PROBES = [
    ("math", "Q: What is 2+2? A:"),
    ("math", "Q: What is 17 * 3? A:"),
    ("code", "def fibonacci(n):"),
    ("code", "def is_prime(n):"),
    ("qa", "Q: What is the capital of France? A:"),
    ("qa", "Q: Who wrote Hamlet? A:"),
    ("logic", "Q: All cats are mammals. Tom is a cat. Therefore Tom is"),
    ("logic", "Q: If it rains, the ground is wet. It is raining. Therefore the ground is"),
]

for mp in models:
    name = os.path.basename(mp)
    try:
        m = AutoModelForCausalLM.from_pretrained(mp, torch_dtype=torch.float32)
        m.eval()
        losses = []
        for cat, p in PROBES:
            ids = tok(p, return_tensors="pt").input_ids
            with torch.no_grad():
                o = m(input_ids=ids, labels=ids)
            losses.append(float(o.loss))
        # generation sanity check
        ids = tok("Q: What is 2+2? A:", return_tensors="pt").input_ids
        with torch.no_grad():
            g = m.generate(ids, max_new_tokens=24, do_sample=False, pad_token_id=tok.eos_token_id)
        gen = tok.decode(g[0][ids.shape[1]:], skip_special_tokens=True)
        out[name] = {
            "status": "ok",
            "params": int(sum(p.numel() for p in m.parameters())),
            "mean_loss": round(sum(losses) / len(losses), 4),
            "losses": {cat: round(l, 4) for (cat, _), l in zip(PROBES, losses)},
            "sample_gen": gen[:180],
        }
        print(name, "-> mean_loss", out[name]["mean_loss"], "| gen:", repr(gen[:90]), flush=True)
    except Exception as e:
        out[name] = {"status": "failed", "error": str(e)[:220]}
        print(name, "FAILED", str(e)[:200], flush=True)

with open("adapter_eval.json", "w") as f:
    json.dump(out, f, indent=2)
print("WROTE adapter_eval.json", flush=True)
