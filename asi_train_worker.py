"""ASI distributed training worker.

One worker trains a LoRA adapter on one benchmark configuration.
Seed: 137 | Classification: WAR-FOOTING

Run by .github/workflows/asi_training.yml with the environment variables:
    WORKER_ID   the matrix worker number
    CONFIG      the benchmark name (mmlu, gsm8k, humaneval, bbh_*)

WHY THE TOKENIZER IS LOADED FROM A LOCAL PATH
----------------------------------------------
huggingface.co resolves, but cdn-lfs.huggingface.co does NOT resolve from the
GitHub runner, so every LFS-backed file fetch dies with

    OSError: We couldn't connect to https://huggingface.co to load the files

AutoTokenizer.from_pretrained("gpt2") needs an LFS file, so it fails on every
worker. The gpt2 tokenizer files are committed under asi/gpt2_tokenizer/ and
loaded with local_files_only=True, so the runner never touches the network for
the tokenizer.
"""
import inspect
import os

import numpy as np
import torch
from datasets import load_dataset
from transformers import AutoTokenizer, GPT2Config, GPT2LMHeadModel, Trainer, TrainingArguments
from peft import LoraConfig, TaskType, get_peft_model

WORKER_ID = int(os.environ.get("WORKER_ID", "1"))
CONFIG = os.environ.get("CONFIG", "mmlu")
SEED = 137

HERE = os.path.dirname(os.path.abspath(__file__))

# The gpt2 tokenizer is committed next to this worker. Look in the obvious
# places so the path works no matter where the worker is invoked from.
_TOKENIZER_CANDIDATES = [
    os.path.join(HERE, "gpt2_tokenizer"),
    os.path.join(HERE, "asi", "gpt2_tokenizer"),
    os.path.join(os.getcwd(), "gpt2_tokenizer"),
    os.path.join(os.getcwd(), "asi", "gpt2_tokenizer"),
]
TOKENIZER_DIR = next((p for p in _TOKENIZER_CANDIDATES if os.path.isdir(p)), None)

torch.manual_seed(SEED + WORKER_ID)
np.random.seed(SEED + WORKER_ID)

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print("Worker %s (%s): %s" % (WORKER_ID, CONFIG, device))

if TOKENIZER_DIR:
    tokenizer = AutoTokenizer.from_pretrained(TOKENIZER_DIR, local_files_only=True)
    print("tokenizer loaded locally from %s" % TOKENIZER_DIR)
else:
    raise RuntimeError("gpt2_tokenizer not found in %s" % _TOKENIZER_CANDIDATES)
tokenizer.pad_token = tokenizer.eos_token

config = GPT2Config(
    vocab_size=50257,
    n_positions=512,
    n_embd=768,
    n_layer=12,
    n_head=12,
)
model = GPT2LMHeadModel(config).to(device)

lora_config = LoraConfig(
    task_type=TaskType.CAUSAL_LM,
    r=16,
    lora_alpha=32,
    lora_dropout=0.1,
    target_modules=["c_attn", "c_proj", "c_fc"],
)
model = get_peft_model(model, lora_config)


def load_benchmark(config_name):
    """Load one benchmark. The second argument is the HF config name and
    every one of these datasets needs an explicit one."""
    if config_name.startswith("bbh_"):
        return load_dataset("lukaemon/bbh", config_name[4:])
    ds_map = {
        "mmlu": ("cais/mmlu", "all"),
        "gsm8k": ("openai/gsm8k", "main"),
        "humaneval": ("openai/openai_humaneval", "openai_humaneval"),
    }
    ds_name, cfg = ds_map[config_name]
    return load_dataset(ds_name, cfg)


def pick_split(dataset):
    """Some datasets (BBH) ship only a test split, never a train split."""
    available = list(dataset.keys())
    for name in ("train", "validation", "test"):
        if name in available:
            return dataset[name]
    raise RuntimeError("no usable split in %s (have %s)" % (CONFIG, available))


def tokenize_fn(examples):
    if CONFIG == "mmlu":
        texts = [
            "Q: %s C: %s A: %s" % (q, c, c[a])
            for q, c, a in zip(examples["question"], examples["choices"], examples["answer"])
        ]
    elif CONFIG == "gsm8k":
        texts = ["Q: %s A: %s" % (q, a) for q, a in zip(examples["question"], examples["answer"])]
    elif CONFIG == "humaneval":
        texts = examples["prompt"]
    else:
        texts = ["%s %s" % (i, t) for i, t in zip(examples["input"], examples["target"])]
    return tokenizer(texts, truncation=True, max_length=512, padding="max_length", return_tensors="pt")


def make_trainer(trainer_class, model, args, dataset):
    """transformers 5 renamed Trainer(tokenizer=...) to processing_class=..."""
    params = inspect.signature(trainer_class.__init__).parameters
    kwargs = {"model": model, "args": args, "train_dataset": dataset}
    if "processing_class" in params:
        kwargs["processing_class"] = tokenizer
    elif "tokenizer" in params:
        kwargs["tokenizer"] = tokenizer
    return trainer_class(**kwargs)


def main():
    dataset = load_benchmark(CONFIG)
    split = pick_split(dataset)
    print("Worker %s using split of %d examples" % (WORKER_ID, len(split)))

    train_data = split.shuffle(seed=SEED).select(range(min(1000, len(split))))

    tokenized = train_data.map(tokenize_fn, batched=True, remove_columns=train_data.column_names)
    tokenized.set_format("pt", columns=["input_ids", "attention_mask"])
    tokenized = tokenized.map(lambda x: {"labels": x["input_ids"].clone()}, batched=True)

    training_args = TrainingArguments(
        output_dir="./output_%s" % WORKER_ID,
        num_train_epochs=1,
        per_device_train_batch_size=2,
        gradient_accumulation_steps=8,
        warmup_steps=50,
        learning_rate=2e-4,
        fp16=torch.cuda.is_available(),
        logging_steps=5,
        save_steps=200,
        save_total_limit=1,
        remove_unused_columns=False,
        report_to="wandb" if os.getenv("WANDB_API_KEY") else "none",
        run_name="asi-%s-%s" % (CONFIG, WORKER_ID),
        dataloader_pin_memory=False,
    )

    trainer = make_trainer(Trainer, model, training_args, tokenized)
    trainer.train()

    out_dir = "./adapter_%s_%s" % (CONFIG, WORKER_ID)
    model.save_pretrained(out_dir)
    print("Worker %s (%s) completed -> %s" % (WORKER_ID, CONFIG, out_dir))


if __name__ == "__main__":
    main()
