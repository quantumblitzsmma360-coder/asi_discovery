import torch, numpy as np, os, json, shutil, traceback, gc

try:
    import peft.tuners.lora.torchao as _torchao
    def _blocked(*a, **k):
        raise RuntimeError("torchao dispatcher disabled for GPT-2 Conv1D")
    _torchao.dispatch_torchao = _blocked
    print("torchao dispatcher disabled", flush=True)
except Exception as e:
    print("torchao patch skipped: " + str(e)[:120], flush=True)

from datasets import load_dataset
from transformers import AutoTokenizer, GPT2LMHeadModel, GPT2Config, Trainer, TrainingArguments
from peft import LoraConfig, get_peft_model, TaskType

torch.manual_seed(137)
np.random.seed(137)
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print("Device: " + str(device), flush=True)
if device.type == "cuda":
    print("GPU: " + torch.cuda.get_device_name(0), flush=True)

tokenizer = AutoTokenizer.from_pretrained("gpt2")
tokenizer.pad_token = tokenizer.eos_token

RESULTS = {}


def build_texts(name, ex):
    if name == "MMLU":
        return ["Q: " + q + " C: " + str(c) + " A: " + str(c[a])
                for q, c, a in zip(ex["question"], ex["choices"], ex["answer"])]
    if name == "GSM8K":
        return ["Q: " + q + " A: " + a for q, a in zip(ex["question"], ex["answer"])]
    if name == "HumanEval":
        return list(ex["prompt"])
    return [str(i) + " " + str(t) for i, t in zip(ex["input"], ex["target"])]


def fresh_model():
    """A FRESH base model per dataset. Saving after each dataset must not reuse
    the same weights - that is why all previous runs produced identical files."""
    cfg = GPT2Config(vocab_size=50257, n_positions=512, n_ctx=512,
                     n_embd=768, n_layer=12, n_head=12, n_inner=3072)
    base = GPT2LMHeadModel(cfg).to(device)
    # Try the explicit Conv1D path first: peft needs the module names to match exactly.
    for tm in (["c_attn", "c_proj", "c_fc"], [r".*c_(attn|proj|fc)$"]):
        try:
            m = get_peft_model(base, LoraConfig(task_type=TaskType.CAUSAL_LM, r=16,
                lora_alpha=32, lora_dropout=0.05, target_modules=tm))
            print("  peft attached " + repr(tm), flush=True)
            return m, True
        except Exception as e:
            print("  peft failed " + repr(tm) + ": " + str(e)[:120], flush=True)
            base = GPT2LMHeadModel(cfg).to(device)
    # Try the explicit Conv1D path first: peft needs the module names to match exactly.
    return base, False


def get_rows(name, ds_name, config, mx):
    ds = load_dataset(ds_name, config) if config else load_dataset(ds_name)
    if name == "MMLU":
        for cand in ("auxiliary_train", "train", "dev", "validation", "test"):
            if cand in ds:
                ds = ds[cand]
                print("  split=" + cand + " n=" + str(len(ds)), flush=True)
                break
    elif name == "GSM8K":
        ds = ds["train"]
    else:
        ds = ds["test"]
    return ds.shuffle(seed=137).select(range(min(mx, len(ds))))


def probe_loss(m, name):
    """Sanity probe so we can detect collapse immediately."""
    losses = []
    probes = ["Q: What is 2+2? A:", "def fibonacci(n):", "Q: The capital of France is A:"]
    for p in probes:
        ids = tokenizer(p, return_tensors="pt").input_ids.to(device)
        with torch.no_grad():
            o = m(input_ids=ids, labels=ids)
        losses.append(float(o.loss))
    return sum(losses) / len(losses), losses


def train_one(name, ds_name, config, mx):
    print("=== " + name + " ===", flush=True)
    try:
        model, peft_ok = fresh_model()
        pre, _ = probe_loss(model, name)
        print("  pre-train probe loss=" + str(round(pre, 4)), flush=True)
        tr = get_rows(name, ds_name, config, mx)
        if len(tr) < 20:
            RESULTS[name] = {"status": "skipped", "error": "rows=" + str(len(tr))}
            print("  SKIP rows=" + str(len(tr)), flush=True)
            del model; gc.collect(); torch.cuda.empty_cache()
            return None
        enc = tr.map(lambda ex: tokenizer(build_texts(name, ex), truncation=True,
                    max_length=512, padding="max_length"), batched=True, remove_columns=tr.column_names)
        enc.set_format("pt", columns=["input_ids", "attention_mask"])
        enc = enc.map(lambda x: {"labels": x["input_ids"].clone()}, batched=True)
        import inspect
        wanted = dict(
            output_dir="./tmp-" + name, num_train_epochs=2,
            per_device_train_batch_size=2, gradient_accumulation_steps=8,
            warmup_ratio=0.05, warmup_steps=50,
            learning_rate=5e-5 if peft_ok else 2e-5,
            fp16=False, bf16=False,
            max_grad_norm=1.0, logging_steps=25,
            save_strategy="no", report_to="none", dataloader_pin_memory=False,
            remove_unused_columns=False, seed=137,
            label_names=["labels"],
        )
        # TrainingArguments signatures drift between transformers versions.
        try:
            sig = set(inspect.signature(TrainingArguments.__init__).parameters)
            kwargs = {k: v for k, v in wanted.items() if k in sig}
            dropped = sorted(set(wanted) - set(kwargs))
            if dropped:
                print("  dropped unsupported args: " + str(dropped), flush=True)
            args = TrainingArguments(**kwargs)
        except Exception as e:
            print("  TrainingArguments failed: " + str(e)[:160], flush=True)
            raise
        import inspect as _insp
        tkw = dict(model=model, args=args, train_dataset=enc)
        tsig = set(_insp.signature(Trainer.__init__).parameters)
        if "processing_class" in tsig:
            tkw["processing_class"] = tokenizer
        elif "tokenizer" in tsig:
            tkw["tokenizer"] = tokenizer
        print("  Trainer kwargs: " + str(sorted(tkw.keys())), flush=True)
        out = Trainer(**tkw).train()
        loss = float(out.training_loss) if out.training_loss is not None else None
        post, pl = probe_loss(model, name)
        print("  post-train probe loss=" + str(round(post, 4)) + " train_loss=" + str(loss), flush=True)
        bad = 0
        for n, p in model.named_parameters():
            if p.requires_grad and not torch.isfinite(p).all():
                bad += 1
        RESULTS[name] = {"status": "ok", "train_loss": loss,
                         "pre_probe_loss": round(pre, 4), "post_probe_loss": round(post, 4),
                         "probe_losses": [round(x, 4) for x in pl],
                         "samples": len(tr), "nonfinite_params": bad, "peft": peft_ok}
        p_out = "./out-" + name
        model.save_pretrained(p_out)
        tokenizer.save_pretrained(p_out)
        print("  SAVED " + p_out + " (post=" + str(round(post, 4)) + ")", flush=True)
        del model, enc, tr
        gc.collect()
        if device.type == "cuda":
            torch.cuda.empty_cache()
        return post
    except Exception as e:
        RESULTS[name] = {"status": "failed", "error": str(e)[:250]}
        print("  FAILED " + str(e)[:200], flush=True)
        traceback.print_exc()
        gc.collect()
        return None


for nm, ds, cfgname, mx in [
    ("GSM8K", "openai/gsm8k", "main", 7473),
    ("MMLU", "cais/mmlu", "all", 12000),
    ("HumanEval", "openai/openai_humaneval", None, 164),
    ("BBH_bool", "lukaemon/bbh", "boolean_expressions", 250),
    ("BBH_causal", "lukaemon/bbh", "causal_judgement", 187),
]:
    train_one(nm, ds, cfgname, mx)

with open("/kaggle/working/training_results.json", "w") as f:
    json.dump({"results": RESULTS}, f, indent=2)
try:
    shutil.make_archive("/kaggle/working/asi_models", "zip", root_dir=".", base_dir=".")
    print("zip ok", flush=True)
except Exception as e:
    print("zip fail " + str(e)[:120], flush=True)
print("=== DONE ===", flush=True)
print(json.dumps(RESULTS, indent=2), flush=True)
