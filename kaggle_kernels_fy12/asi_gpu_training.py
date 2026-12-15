import torch, numpy as np, os, json, shutil, traceback

# Kaggle's peft dispatches Conv1D LoRA to a torchao path that raises.
# Disable that dispatcher so the standard layer dispatcher is used.
try:
    import peft.tuners.lora.torchao as _torchao
    _torchao.dispatch_torchao = lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("torchao dispatcher disabled for GPT-2 Conv1D"))
    print("torchao dispatcher disabled")
except Exception as e:
    print("torchao patch skipped: " + str(e)[:120])

from datasets import load_dataset
from transformers import AutoTokenizer, GPT2LMHeadModel, GPT2Config, Trainer, TrainingArguments
from peft import LoraConfig, get_peft_model, TaskType

torch.manual_seed(137)
np.random.seed(137)
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print("Device: " + str(device))
if device.type == "cuda":
    print("GPU: " + torch.cuda.get_device_name(0))

tokenizer = AutoTokenizer.from_pretrained("gpt2")
tokenizer.pad_token = tokenizer.eos_token
cfg = GPT2Config(vocab_size=50257, n_positions=512, n_ctx=512,
                 n_embd=768, n_layer=12, n_head=12, n_inner=3072)
model = GPT2LMHeadModel(cfg).to(device)

peft_ok = False
for tm in (["c_attn", "c_proj", "c_fc"], [r".*c_(attn|proj|fc)$"]):
    try:
        model = get_peft_model(model, LoraConfig(task_type=TaskType.CAUSAL_LM, r=16,
            lora_alpha=32, lora_dropout=0.1, target_modules=tm))
        print("peft attached with target " + repr(tm))
        peft_ok = True
        break
    except Exception as e:
        print("peft failed for " + repr(tm) + ": " + type(e).__name__ + " " + str(e)[:150])
        traceback.print_exc()
if not peft_ok:
    print("FALLING BACK to full fine-tune (no LoRA)")
model.print_trainable_parameters() if peft_ok else print("full model trainable")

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


def train_one(name, ds_name, sub=None, mx=3000):
    print("=== " + name + " ===")
    try:
        ds = load_dataset(ds_name, sub) if sub else load_dataset(ds_name)
        tr = ds["train"].shuffle(seed=137).select(range(min(mx, len(ds["train"]))))
        enc = tr.map(lambda ex: tokenizer(build_texts(name, ex), truncation=True,
                    max_length=512, padding="max_length"), batched=True, remove_columns=tr.column_names)
        enc.set_format("pt", columns=["input_ids", "attention_mask"])
        enc = enc.map(lambda x: {"labels": x["input_ids"].clone()}, batched=True)
        args = TrainingArguments(output_dir="./o-" + name, num_train_epochs=1,
            per_device_train_batch_size=4, gradient_accumulation_steps=4, warmup_steps=50,
            learning_rate=2e-4, fp16=(device.type == "cuda"), logging_steps=10,
            save_steps=500, save_total_limit=1, remove_unused_columns=False,
            report_to="none", dataloader_pin_memory=False)
        out = Trainer(model=model, args=args, train_dataset=enc, tokenizer=tokenizer).train()
        loss = float(out.training_loss) if out.training_loss is not None else None
        RESULTS[name] = {"loss": loss, "status": "ok", "samples": len(tr)}
        print(name + " loss=" + str(loss))
    except Exception as e:
        RESULTS[name] = {"status": "failed", "error": str(e)[:250]}
        print(name + " FAILED " + str(e)[:200])


for nm, ds, sub, mx in [("MMLU", "cais/mmlu", "all", 6000), ("GSM8K", "openai/gsm8k", None, 4000),
                        ("HumanEval", "openai/openai_humaneval", None, 164),
                        ("BBH_bool", "lukaemon/bbh", "boolean_expressions", 250),
                        ("BBH_causal", "lukaemon/bbh", "causal_judgement", 187)]:
    train_one(nm, ds, sub, mx)

for nm in list(RESULTS.keys()):
    try:
        model.save_pretrained("./adapter-" + nm)
        print("SAVED adapter-" + nm)
    except Exception as e:
        print("save fail " + nm + ": " + str(e)[:100])

with open("/kaggle/working/training_results.json", "w") as f:
    json.dump(RESULTS, f, indent=2)
try:
    shutil.make_archive("/kaggle/working/asi_adapters", "zip", root_dir=".", base_dir=".")
    print("zip ok")
except Exception as e:
    print("zip fail " + str(e)[:120])
print("=== DONE ===")
print(json.dumps(RESULTS, indent=2))
