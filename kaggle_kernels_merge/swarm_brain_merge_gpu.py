"""ASI Swarm brain merge on GPU: swarm findings -> shared model.

Input: swarm_results.json (task/solution pairs produced by the 1000-agent swarm)
Base:  the Kaggle-trained MMLU model (out-MMLU) if present, else gpt2
Output: a trained model + merge_report.json + a zip for download
"""
import torch, numpy as np, os, json, shutil, traceback, inspect

from transformers import AutoTokenizer, AutoModelForCausalLM, Trainer, TrainingArguments

torch.manual_seed(137)
np.random.seed(137)
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print("Device: " + str(device), flush=True)
if device.type == "cuda":
    print("GPU: " + torch.cuda.get_device_name(0), flush=True)

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else "/kaggle/working"
CANDIDATES = [
    os.path.join(HERE, "out-MMLU"),
    os.path.join(HERE, "out-GSM8K"),
    os.path.join(HERE, "base"),
]
BASE = None
for c in CANDIDATES:
    if os.path.isdir(c) and os.path.exists(os.path.join(c, "config.json")):
        BASE = c
        break
if BASE is None:
    print("no local base found; using gpt2", flush=True)
    BASE = "gpt2"
print("BASE:", BASE, flush=True)

tok = AutoTokenizer.from_pretrained("gpt2")
tok.pad_token = tok.eos_token

# Discover the dataset mount path - Kaggle names it after the dataset slug, but the
# exact directory can differ, so scan /kaggle/input instead of guessing.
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
if not os.path.exists(PAIRS_PATH):
    print("NO DATA FOUND - listing input tree", flush=True)
    for root, dirs, files in os.walk("/kaggle/input"):
        for fn in files[:5]:
            print("  ", os.path.join(root, fn), flush=True)
        break
pairs = []
try:
    with open(PAIRS_PATH) as f:
        pairs = json.load(f)
except Exception as e:
    print("no swarm_results.json:", str(e)[:160], flush=True)
print("pairs:", len(pairs), flush=True)

MAX_LEN = 512
rows = []
for p in pairs:
    task = str(p.get("task") or "").strip()
    sol = str(p.get("solution") or "").strip()
    if not task or len(sol) < 150:
        continue
    head = "### TASK\n" + task + "\n\n### SOLUTION\n"
    ids_p = tok(head, truncation=True, max_length=MAX_LEN - 192)["input_ids"]
    ids_a = tok(sol, truncation=True, max_length=320)["input_ids"]
    ids = (ids_p + ids_a)[:MAX_LEN]
    labels = ([-100] * len(ids_p) + ids_a)[:MAX_LEN]
    rows.append({"input_ids": ids, "labels": labels})
print("training rows:", len(rows), flush=True)

if not rows:
    print("nothing to train", flush=True)
    raise SystemExit(0)

try:
    model = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.float32)
except Exception as e:
    print("base load failed, using gpt2:", str(e)[:140], flush=True)
    model = AutoModelForCausalLM.from_pretrained("gpt2", torch_dtype=torch.float32)
model.to(device)
model.train()
print("params:", sum(p.numel() for p in model.parameters()), flush=True)


from dataclasses import dataclass


@dataclass
class PadCollator:
    """Pad ragged (variable-length) rows to the batch max and mask labels."""
    tokenizer: object
    pad_to_multiple_of: int = 8

    def __call__(self, features):
        import torch as _t
        pad_id = self.tokenizer.pad_token_id
        if pad_id is None:
            pad_id = self.tokenizer.eos_token_id
        maxlen = max(len(f["input_ids"]) for f in features)
        if self.pad_to_multiple_of:
            m = self.pad_to_multiple_of
            maxlen = ((maxlen + m - 1) // m) * m
        input_ids, labels, attn = [], [], []
        for f in features:
            ids = list(f["input_ids"])
            lab = list(f["labels"])
            pad = maxlen - len(ids)
            input_ids.append(ids + [pad_id] * pad)
            labels.append(lab + [-100] * pad)
            attn.append([1] * len(ids) + [0] * pad)
        return {
            "input_ids": _t.tensor(input_ids, dtype=_t.long),
            "labels": _t.tensor(labels, dtype=_t.long),
            "attention_mask": _t.tensor(attn, dtype=_t.long),
        }


class DS(torch.utils.data.Dataset):
    def __init__(self, r): self.r = r
    def __len__(self): return len(self.r)
    def __getitem__(self, i): return self.r[i]


wanted = dict(
    output_dir="/kaggle/working/swarm_brain_v1",
    num_train_epochs=3,
    per_device_train_batch_size=2,
    gradient_accumulation_steps=8,
    learning_rate=3e-5,
    warmup_steps=40,
    max_grad_norm=1.0,
    logging_steps=10,
    save_strategy="no",
    report_to="none",
    remove_unused_columns=False,
    seed=137,
    label_names=["labels"],
    dataloader_pin_memory=False,
    fp16=False,
    bf16=(device.type == "cuda"),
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

OUT = "/kaggle/working/swarm_brain_v1"
model.save_pretrained(OUT)
tok.save_pretrained(OUT)
with open(os.path.join(OUT, "merge_report.json"), "w") as f:
    json.dump({"pairs_in": len(pairs), "rows": len(rows), "train_loss": loss,
               "base": BASE, "epochs": 3, "lr": 3e-5}, f, indent=2)
try:
    shutil.make_archive("/kaggle/working/swarm_brain", "zip", root_dir=OUT, base_dir=".")
    print("zip ok", flush=True)
except Exception as e:
    print("zip fail", str(e)[:140], flush=True)
with open("/kaggle/working/merge_results.json", "w") as f:
    json.dump({"train_loss": loss, "rows": len(rows), "pairs_in": len(pairs), "base": BASE}, f, indent=2)
print("=== MERGE DONE ===", flush=True)
