import torch
import json
import os
import sys

sys.path.append("/c/Users/Kashy/asi_discovery")

print("PyTorch version:", torch.__version__)
print("CUDA available:", torch.cuda.is_available())
if torch.cuda.is_available():
    print("GPU:", torch.cuda.get_device_name(0))

print("\nLoading reflective_neuralese_best.pt...")
checkpoint = torch.load("/c/Users/Kashy/asi_discovery/reflective_neuralese_best.pt", map_location="cpu")
print("Checkpoint keys:", checkpoint.keys() if isinstance(checkpoint, dict) else "Not a dict")
print("Checkpoint type:", type(checkpoint))

print("\nLoading deterministic_asi_genome.pt...")
det_checkpoint = torch.load("/c/Users/Kashy/asi_discovery/deterministic_asi/deterministic_asi_genome.pt", map_location="cpu")
print("Det checkpoint keys:", det_checkpoint.keys() if isinstance(det_checkpoint, dict) else "Not a dict")
print("Det checkpoint type:", type(det_checkpoint))
