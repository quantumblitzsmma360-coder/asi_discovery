"""ASI Swarm brain merge: turn swarm findings into a shared model artifact.

The loop:
  1. Collect verified swarm outputs (the "collective memory").
  2. Build a training set from them: each output becomes a (prompt -> output) pair.
  3. Fine-tune a base GPT-2 (or continue from the Kaggle-trained MMLU/GSM8K model) on that set.
  4. Publish the resulting adapter to the coordinator so every agent gets the improved brain.

This is the "shared LoRA brain" made concrete: agent work -> model -> agent work.
"""
import json, os, sys, glob, sqlite3, time, argparse, torch

ROOT = os.path.dirname(os.path.abspath(__file__))
HUB_DB = os.path.join(ROOT, ".agent", "swarm_local.db")
BASE_DIR = os.path.join(ROOT, "kaggle_out_v10c")


def collect_pairs(db_path, limit=4000, min_chars=400):
    """Pull swarm results and turn each into a training pair."""
    if not os.path.exists(db_path):
        return []
    db = sqlite3.connect(db_path)
    rows = db.execute("SELECT task_id, result FROM results WHERE LENGTH(result) > ? "
                      "ORDER BY ts DESC LIMIT ?", (min_chars, limit)).fetchall()
    db.close()
    pairs = []
    seen = set()
    for task_id, result in rows:
        if not result:
            continue
        # task description is the prompt
        try:
            db2 = sqlite3.connect(db_path)
            t = db2.execute("SELECT description FROM tasks WHERE id=?", (task_id,)).fetchone()
            db2.close()
        except Exception:
            t = None
        desc = (t[0] if t else "") or ""
        if not desc:
            desc = "Produce a rigorous technical solution for this engineering task."
        key = (desc[:120], result[:120])
        if key in seen:
            continue
        seen.add(key)
        pairs.append((desc, result))
    return pairs


def build_dataset(pairs, tok, max_len=512):
    import torch
    rows = []
    for prompt, answer in pairs:
        p = "### TASK\n" + prompt.strip() + "\n\n### SOLUTION\n"
        a = answer.strip()
        ids_p = tok(p, truncation=True, max_length=max_len - 128)["input_ids"]
        ids_a = tok(a, truncation=True, max_length=256)["input_ids"]
        ids = ids_p + ids_a
        labels = [-100] * len(ids_p) + ids_a
        rows.append({"input_ids": ids, "labels": labels})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.path.join(BASE_DIR, "out-MMLU"))
    ap.add_argument("--out", default=os.path.join(ROOT, "swarm_brain", "v1"))
    ap.add_argument("--limit", type=int, default=4000)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--lr", type=float, default=2e-5)
    args = ap.parse_args()

    from transformers import AutoTokenizer, AutoModelForCausalLM, Trainer, TrainingArguments
    import inspect

    pairs = collect_pairs(HUB_DB, limit=args.limit)
    print("collected pairs:", len(pairs), flush=True)
    if len(pairs) < 20:
        print("not enough swarm data yet", flush=True)
        return

    tok = AutoTokenizer.from_pretrained("gpt2")
    tok.pad_token = tok.eos_token
    rows = build_dataset(pairs, tok)
    print("tokenized rows:", len(rows), flush=True)

    model = AutoModelForCausalLM.from_pretrained(args.base, torch_dtype=torch.float32)
    model.train()

    class DS(torch.utils.data.Dataset):
        def __init__(self, r): self.r = r
        def __len__(self): return len(self.r)
        def __getitem__(self, i): return self.r[i]

    wanted = dict(
        output_dir=args.out, num_train_epochs=args.epochs,
        per_device_train_batch_size=1, gradient_accumulation_steps=8,
        learning_rate=args.lr, warmup_steps=50, max_grad_norm=1.0,
        logging_steps=20, save_strategy="no", report_to="none",
        remove_unused_columns=False, seed=137, label_names=["labels"],
        dataloader_pin_memory=False, fp16=False, bf16=False,
    )
    sig = set(inspect.signature(TrainingArguments.__init__).parameters)
    kwargs = {k: v for k, v in wanted.items() if k in sig}
    targs = TrainingArguments(**kwargs)

    tkw = dict(model=model, args=targs, train_dataset=DS(rows))
    tsig = set(inspect.signature(Trainer.__init__).parameters)
    if "processing_class" in tsig:
        tkw["processing_class"] = tok
    elif "tokenizer" in tsig:
        tkw["tokenizer"] = tok
    trainer = Trainer(**tkw)
    out = trainer.train()
    loss = float(out.training_loss) if out.training_loss is not None else None
    print("train_loss:", loss, flush=True)

    os.makedirs(args.out, exist_ok=True)
    model.save_pretrained(args.out)
    tok.save_pretrained(args.out)
    with open(os.path.join(args.out, "merge_report.json"), "w") as f:
        json.dump({"pairs": len(pairs), "rows": len(rows), "train_loss": loss,
                   "base": args.base, "created": time.time()}, f, indent=2)
    print("SAVED", args.out, flush=True)


if __name__ == "__main__":
    main()
