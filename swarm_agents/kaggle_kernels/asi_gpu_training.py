import torch, numpy as np, os, json, re
from datasets import load_dataset
from transformers import AutoTokenizer, GPT2LMHeadModel, GPT2Config, Trainer, TrainingArguments
from peft import LoraConfig, get_peft_model, TaskType

torch.manual_seed(137)
np.random.seed(137)

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print("Device: " + str(device))
if device.type == "cuda":
    print("GPU: " + torch.cuda.get_device_name(0))
    print("MemGB: " + str(round(torch.cuda.get_device_properties(0).total_memory / 1e9, 1)))

tokenizer = AutoTokenizer.from_pretrained("gpt2")
tokenizer.pad_token = tokenizer.eos_token

cfg = GPT2Config(
    vocab_size=50257, n_positions=512, n_ctx=512,
    n_embd=768, n_layer=12, n_head=12, n_inner=3072,
)
model = GPT2LMHeadModel(cfg).to(device)
print("Params: " + str(sum(p.numel() for p in model.parameters())))

# GPT-2 uses Conv1D -> module names are c_attn/c_proj/c_fc but peft needs
# to match Conv1D. Use regex on the linear layer names.
target = r".*c_(attn|proj|fc)$"
lcfg = LoraConfig(
    task_type=TaskType.CAUSAL_LM, r=16, lora_alpha=32, lora_dropout=0.1,
    target_modules=target,
)
try:
    model = get_peft_model(model, lcfg)
except Exception as e:
    print("regex target failed (" + str(e)[:160] + "), falling back to explicit names")
    lcfg = LoraConfig(
        task_type=TaskType.CAUSAL_LM, r=16, lora_alpha=32, lora_dropout=0.1,
        target_modules=["c_attn", "c_proj", "c_fc"],
    )
    model = get_peft_model(model, lcfg)

model.print_trainable_parameters()
RESULTS = {}


def build_texts(name, examples):
    if name == "MMLU":
        return ["Q: " + q + " C: " + str(c) + " A: " + str(c[a])
                for q, c, a in zip(examples["question"], examples["choices"], examples["answer"])]
    if name == "GSM8K":
        return ["Q: " + q + " A: " + a for q, a in zip(examples["question"], examples["answer"])]
    if name == "HumanEval":
        return list(examples["prompt"])
    return [str(i) + " " + str(t) for i, t in zip(examples["input"], examples["target"])]


def train_one(name, ds_name, sub=None, max_samples=4000, epochs=1):
    print("")
    print("=== Training " + name + " ===")
    try:
        if sub:
            ds = load_dataset(ds_name, sub)
        else:
            ds = load_dataset(ds_name)
        train = ds["train"].shuffle(seed=137).select(range(min(max_samples, len(ds["train"]))))
        enc = train.map(lambda ex: tokenizer(build_texts(name, ex), truncation=True,
                                             max_length=512, padding="max_length"),
                        batched=True, remove_columns=train.column_names)
        enc.set_format("pt", columns=["input_ids", "attention_mask"])
        enc = enc.map(lambda x: {"labels": x["input_ids"].clone()}, batched=True)
        args = TrainingArguments(
            output_dir="./out-" + name.replace("_", "-"),
            num_train_epochs=epochs,
            per_device_train_batch_size=4,
            gradient_accumulation_steps=4,
            warmup_steps=50,
            learning_rate=2e-4,
            fp16=(device.type == "cuda"),
            logging_steps=10,
            save_steps=500,
            save_total_limit=1,
            remove_unused_columns=False,
            report_to="none",
            dataloader_pin_memory=False,
        )
        tr = Trainer(model=model, args=args, train_dataset=enc, tokenizer=tokenizer)
        out = tr.train()
        loss = float(out.training_loss) if out.training_loss is not None else None
        RESULTS[name] = {"loss": loss, "status": "ok", "samples": len(train)}
        print(name + " done. loss=" + str(loss))
        return loss
    except Exception as e:
        import traceback
        RESULTS[name] = {"status": "failed", "error": str(e)[:300]}
        print(name + " FAILED: " + str(e)[:300])
        traceback.print_exc()
        return None


for nm, ds, sub, mx in [
    ("MMLU", "cais/mmlu", "all", 6000),
    ("GSM8K", "openai/gsm8k", None, 4000),
    ("HumanEval", "openai/openai_humaneval", None, 164),
    ("BBH_bool", "lukaemon/bbh", "boolean_expressions", 250),
    ("BBH_causal", "lukaemon/bbh", "causal_judgement", 187),
]:
    train_one(nm, ds, sub, mx)

for nm in list(RESULTS.keys()):
    try:
        model.save_pretrained("./adapter-" + nm.replace("_", "-"))
        print("saved adapter " + nm)
    except Exception as e:
        print("save fail " + nm + ": " + str(e)[:120])

with open("/kaggle/working/training_results.json", "w") as f:
    json.dump(RESULTS, f, indent=2)
print("")
print("=== TRAINING COMPLETE ===")
print(json.dumps(RESULTS, indent=2))
