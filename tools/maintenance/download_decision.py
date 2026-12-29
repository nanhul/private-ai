"""Explicitly download the optional MIT-licensed multilingual NLI model."""
import os
from pathlib import Path
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
from huggingface_hub import snapshot_download

target = Path(__file__).resolve().parents[2] / "data" / "decision-model"
snapshot_download("MoritzLaurer/mDeBERTa-v3-base-mnli-xnli", local_dir=str(target),
                  allow_patterns=["*.json", "*.model", "*.safetensors", "*.txt"])
print("Decision model ready:", target)
