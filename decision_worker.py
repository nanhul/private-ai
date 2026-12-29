"""Local NLI classifier. JSON lines in and out; never contacts a model hub."""
import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

import json
import sys
from pathlib import Path


class Classifier:
    def __init__(self, path, precision="fp32"):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        torch.set_num_threads(min(8, os.cpu_count() or 4))
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(str(path), local_files_only=True)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            str(path), local_files_only=True, use_safetensors=True).float().eval()
        if precision == "int8":
            self.model = torch.ao.quantization.quantize_dynamic(
                self.model, {torch.nn.Linear}, dtype=torch.qint8)
        elif precision == "fp16":
            self.model = self.model.half()
        elif precision != "fp32":
            raise ValueError("Unsupported precision")
        self.entail = next((int(k) for k, v in self.model.config.id2label.items()
                            if "entail" in v.lower()), None)
        self.contra = next((int(k) for k, v in self.model.config.id2label.items()
                            if "contrad" in v.lower()), None)
        if self.entail is None or self.contra is None:
            raise ValueError("Model has no NLI label mapping")

    def classify(self, text, labels):
        torch = self.torch
        german = {"Invoice": "eine Rechnung", "Work": "berufliche Angelegenheiten",
                  "Family": "die Familie", "Friends": "Freunde",
                  "Newsletter": "einen Newsletter", "Advertisement": "Werbung"}
        hypotheses = ["Diese Nachricht betrifft " + german.get(label, label) + "." for label in labels]
        inputs = self.tokenizer([text[:16000]] * len(labels), hypotheses, padding=True,
                                truncation="only_first", max_length=512, return_tensors="pt")
        with torch.inference_mode():
            logits = self.model(**inputs).logits.float()
            scores = torch.softmax(logits[:, [self.contra, self.entail]], dim=-1)[:, 1]
        return {label: round(float(score), 5) for label, score in zip(labels, scores)}


if __name__ == "__main__":
    model = Classifier(Path(sys.argv[1]), sys.argv[2])
    for line in sys.stdin:
        try:
            request = json.loads(line)
            result = {"scores": model.classify(request["text"], request["labels"])}
        except Exception as exc:
            result = {"error": str(exc)[:300]}
        print(json.dumps(result, ensure_ascii=True), flush=True)
