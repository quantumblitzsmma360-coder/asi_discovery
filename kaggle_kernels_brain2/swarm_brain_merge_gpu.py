"""The shared brain, trained on the swarm's own findings.

The first version used gpt2, which has one thousand and twenty four
positions, so a solution was cut in half, and it is not an instruction
model, so it never learned to answer. The loss fell to one point eight
four and the held out scores stayed at thirty percent on MMLU and zero on
GSM8K, which is what overfitting a small model on a narrow corpus looks
like.

This version uses a base model with a long context and an instruction
tuning, so the whole solution fits and the model learns the shape of the
answer. The context length is raised to the model limit, the sequence
length is raised with it, and the learning rate and the warmup are set
for a single pass over the corpus.
"""
import torch, numpy as np, os, json, shutil, traceback, inspect

from transformers import AutoTokenizer, AutoModelForCausalLM, Trainer, TrainingArguments

torch.manual_seed(137)
np.random.seed(137)
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print("Device: " + str(device), flush=True)
if device.type == "cuda":
    print("GPU: " + torch.cuda.get_device_name(0), flush=True)
    try:
        print("VRAM GB: %.1f" % (torch.cuda.get_device_properties(0).total_memory / 1e9), flush=True)
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else "/kaggle/working"

# The base model. It is an instruction model with a long context, so the
# solutions fit whole and the model learns to answer rather than to
# continue. The order is a preference: the first one that loads wins.
BASE_CANDIDATES = [
    "Qwen/Qwen2.5-0.5B-Instruct",
    "Qwen/Qwen2.5-1.5B-Instruct",
    "HuggingFaceTB/SmolLM2-1.7B-Instruct",
    "gpt2",
]
BASE = None
for c in BASE_CANDIDATES:
    try:
        AutoTokenizer.from_pretrained(c)
        BASE = c
        break
    except Exception as e:
        print("base %s not available: %s" % (c, str(e)[:80]), flush=True)
if BASE is None:
    BASE = "gpt2"
print("BASE:", BASE, flush=True)

tok = AutoTokenizer.from_pretrained(BASE)
if tok.pad_token is None:
    tok.pad_token = tok.eos_token
tok.padding_side = "right"

# the context length of the base model, so the sequences are cut to what
# the model can actually take
MAX_POS = 1024
try:
    from transformers import AutoConfig
    cfg = AutoConfig.from_pretrained(BASE)
    for attr in ("max_position_embeddings", "n_positions", "n_ctx"):
        v = getattr(cfg, attr, None)
        if v:
            MAX_POS = int(v)
            break
except Exception:
    pass
MAX_LEN = min(MAX_POS, 2048)
print("MAX_POS:", MAX_POS, "| MAX_LEN:", MAX_LEN, flush=True)

# Discover the dataset mount path
PAIRS_PATH = os.path.join(HERE, "swarm_results.json")
if not os.path.exists(PAIRS_PATH):
    for root, _dirs, files in os.walk("/kaggle/input"):
        for fn in files:
            if fn == "swarm_results.json":
                PAIRS_PATH = os.path.join(root, fn)
                break
        if os.path.exists(PAIRS_PATH):
            break
print("input dirs:", os.listdir("/kaggle/input") if os.path.isdir("/kaggle/input") else "none", flush=True)
print("PAIRS_PATH:", PAIRS_PATH, flush=True)
pairs = []
try:
    with open(PAIRS_PATH) as f:
        pairs = json.load(f)
except Exception as e:
    print("no swarm_results.json:", str(e)[:160], flush=True)
print("pairs:", len(pairs), flush=True)

HEAD = "### Instruction:\n"
SEP = "\n\n### Response:\n"


def build(tok, task, sol, max_len):
    head = HEAD + task.strip()
    body = SEP + sol.strip()
    h = tok(head, truncation=True, max_length=max_len // 2)["input_ids"]
    b = tok(body, truncation=True, max_length=max_len - len(h) - 1)["input_ids"]
    ids = (h + b)[:max_len]
    labels = ([-100] * len(h) + b)[:max_len]
    if len(labels) < 8:
        return None
    return {"input_ids": ids, "labels": labels, "length": len(ids)}


rows = []
for p in pairs:
    task = str(p.get("task") or "").strip()
    sol = str(p.get("solution") or "").strip()
    if not task or len(sol) < 150:
        continue
    r = build(tok, task, sol, MAX_LEN)
    if r:
        rows.append(r)
print("rows:", len(rows), flush=True)
if rows:
    ls = [r["length"] for r in rows]
    print("the length: the mean %.0f the max %d the full %d" % (
        sum(ls) / len(ls), max(ls), sum(1 for x in ls if x >= MAX_LEN)), flush=True)


class DS:
    def __init__(self, r):
        self.r = r

    def __len__(self):
        return len(self.r)

    def __getitem__(self, i):
        return self.r[i]


class PadCollator:
    def __init__(self, tok):
        self.t = tok
        self.pad = tok.pad_token_id if tok.pad_token_id is not None else 0

    def __call__(self, features):
        n = max(len(f["input_ids"]) for f in features)
        ids = []
        lab = []
        att = []
        for f in features:
            k = n - len(f["input_ids"])
            ids.append(f["input_ids"] + [self.pad] * k)
            lab.append(f["labels"] + [-100] * k)
            att.append([1] * len(f["input_ids"]) + [0] * k)
        import torch as _t
        return {"input_ids": _t.tensor(ids), "labels": _t.tensor(lab),
                "attention_mask": _t.tensor(att)}


try:
    model = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.float32)
except Exception as e:
    print("the base load failed, falling back to gpt2:", str(e)[:140], flush=True)
    BASE = "gpt2"
    model = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.float32)
print("the parameters: %.1fM" % (sum(p.numel() for p in model.parameters()) / 1e6), flush=True)

wanted = dict(
    output_dir="/kaggle/working/out",
    num_train_epochs=2,
    per_device_train_batch_size=1,
    gradient_accumulation_steps=16,
    learning_rate=3e-5,
    warmup_ratio=0.05,
    max_grad_norm=1.0,
    logging_steps=20,
    save_strategy="no",
    report_to="none",
    remove_unused_columns=False,
    seed=137,
    label_names=["labels"],
    dataloader_pin_memory=False,
    fp16=False,
    bf16=(device.type == "cuda" and torch.cuda.is_bf16_supported()),
    gradient_checkpointing=True,
    optim="adamw_torch",
    lr_scheduler_type="cosine",
)
sig = set(inspect.signature(TrainingArguments.__init__).parameters)
kwargs = {k: v for k, v in wanted.items() if k in sig}
targs = TrainingArguments(**kwargs)
tkw = dict(model=model, args=targs, train_dataset=DS(rows), data_collator=PadCollator(tok))
tsig = set(inspect.signature(Trainer.__init__).parameters)
if "processing_class" in tsig:
    tkw["processing_class"] = tok
elif "tokenizer" in tsig:
    tkw["tokenizer"] = tok
trainer = Trainer(**tkw)
out = trainer.train()
loss = float(out.training_loss) if out.training_loss is not None else None
print("TRAIN_LOSS:", loss, flush=True)

OUT = "/kaggle/working/swarm_brain_v2"
model.config.use_cache = True
model.save_pretrained(OUT)
tok.save_pretrained(OUT)
try:
    import json as _j
    _j.dump({"train_loss": loss, "rows": len(rows), "pairs_in": len(pairs),
             "base": BASE, "max_len": MAX_LEN, "epochs": 2, "lr": 3e-5},
            open("/kaggle/working/merge_report.json", "w"), indent=2)
except Exception as e:
    print("the report failed:", str(e)[:80], flush=True)
print("SAVED:", OUT, flush=True)
