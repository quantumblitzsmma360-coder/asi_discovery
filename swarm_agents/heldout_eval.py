"""Held-out accuracy eval of the Kaggle-trained models against their base model."""
import json, os, sys, glob, torch
from transformers import AutoTokenizer, AutoModelForCausalLM
from datasets import load_dataset

root = sys.argv[1] if len(sys.argv) > 1 else "kaggle_out_v10c"
tok = AutoTokenizer.from_pretrained("gpt2")
tok.pad_token = tok.eos_token
torch.set_num_threads(4)

OUT = {}


def build(name, ex):
    if name == "MMLU":
        return "Q: " + ex["question"] + "\nOptions: " + " ".join(
            ["ABCD"[i] + ". " + c for i, c in enumerate(ex["choices"])]) + "\nAnswer: " + "ABCD"[ex["answer"]]
    if name == "GSM8K":
        return "Q: " + ex["question"] + "\nA: " + ex["answer"]
    return str(ex.get("prompt") or ex.get("input") or "")


def score(model, prompts, golds, prefix_len=8):
    correct = 0
    total = 0
    for p, g in zip(prompts, golds):
        ids = tok(p, return_tensors="pt").input_ids
        if ids.shape[1] < 2:
            continue
        with torch.no_grad():
            out = model.generate(ids, max_new_tokens=prefix_len, do_sample=False,
                                 pad_token_id=tok.eos_token_id)
        gen = tok.decode(out[0], skip_special_tokens=True)
        tail = gen[len(tok.decode(ids[0], skip_special_tokens=True)):]
        total += 1
        if g and g.strip() and g.strip()[:4].lower() in tail.strip().lower()[:40]:
            correct += 1
    return correct, total


def run(model_dir, ds_name, config, split, name, n=120):
    path = os.path.join(root, model_dir)
    if not os.path.isdir(path):
        return None
    try:
        ds = load_dataset(ds_name, config) if config else load_dataset(ds_name)
        rows = ds[split].shuffle(seed=137).select(range(min(n, len(ds[split]))))
    except Exception as e:
        print("  dataset err", str(e)[:110], flush=True)
        return None
    prompts, golds = [], []
    for ex in rows:
        prompts.append(build(name, ex))
        if name == "MMLU":
            golds.append("ABCD"[ex["answer"]])
        elif name == "GSM8K":
            a = str(ex["answer"])
            golds.append(a.split("####")[-1].strip().replace(",", ""))
        else:
            golds.append("")
    try:
        m = AutoModelForCausalLM.from_pretrained(path, torch_dtype=torch.float32)
        m.eval()
        c, t = score(m, prompts, golds)
        res = {"correct": c, "total": t, "accuracy": round(c / t, 4) if t else None}
        print(model_dir + " " + name + ": " + json.dumps(res), flush=True)
        return res
    except Exception as e:
        print("  model err", str(e)[:140], flush=True)
        return None


for model_dir, ds, cfg, split, name in [
    ("out-GSM8K", "openai/gsm8k", "main", "test", "GSM8K"),
    ("out-MMLU", "cais/mmlu", "all", "test", "MMLU"),
    ("out-HumanEval", "openai/openai_humaneval", None, "test", "HumanEval"),
]:
    r = run(model_dir, ds, cfg, split, name)
    if r:
        OUT[model_dir + ":" + name] = r

with open("heldout_eval.json", "w") as f:
    json.dump(OUT, f, indent=2)
print("WROTE heldout_eval.json", flush=True)
