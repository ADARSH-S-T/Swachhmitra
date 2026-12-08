"""Train & evaluate the fine-tuned MobileNetV3-Small environmental waste classifier.

Saves artifacts to backend/models/waste_env_v1/:
- model.pt
- class_mapping.json
- preprocessing_config.json
- training_config.json
- evaluation_report.json
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import numpy as np
from PIL import Image
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

from ml.modeling import (
    IMAGENET_MEAN,
    IMAGENET_STD,
    build_classifier_model,
    build_eval_transform,
    build_train_transform,
)
from ml.prepare_env_dataset import DATASET_VERSION, ENV_CLASSES

MODEL_VERSION = "waste_env_v1.0.0"


class EnvImageDataset(Dataset):
    def __init__(self, records: list[dict], label_to_index: dict[str, int], transform):
        self.records = records
        self.label_to_index = label_to_index
        self.transform = transform

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, idx: int):
        rec = self.records[idx]
        with Image.open(rec["filepath"]) as img:
            tensor = self.transform(img.convert("RGB"))
        return tensor, self.label_to_index[rec["label"]]


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def compute_fpr_fnr(cm: np.ndarray, labels: list[str]) -> dict:
    per_class = {}
    total = int(cm.sum())
    for i, label in enumerate(labels):
        tp = int(cm[i, i])
        fn = int(cm[i, :].sum() - tp)
        fp = int(cm[:, i].sum() - tp)
        tn = total - tp - fn - fp
        fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
        fnr = fn / (fn + tp) if (fn + tp) > 0 else 0.0
        per_class[label] = {"fpr": round(fpr, 4), "fnr": round(fnr, 4)}
    return per_class


def train_and_evaluate(
    splits_file: Path,
    output_dir: Path,
    image_size: int = 224,
    batch_size: int = 32,
    epochs: int = 5,
    lr: float = 4e-4,
    confidence_threshold: float = 0.45,
    seed: int = 42,
) -> dict:
    with open(splits_file, "r", encoding="utf-8") as f:
        splits = json.load(f)

    train_records = splits["train"]
    val_records = splits["val"]
    test_records = splits["test"]

    label_to_index = {lbl: idx for idx, lbl in enumerate(ENV_CLASSES)}
    index_to_label = {str(idx): lbl for idx, lbl in enumerate(ENV_CLASSES)}

    set_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    train_ds = EnvImageDataset(train_records, label_to_index, build_train_transform(image_size))
    val_ds = EnvImageDataset(val_records, label_to_index, build_eval_transform(image_size))
    test_ds = EnvImageDataset(test_records, label_to_index, build_eval_transform(image_size))

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False, num_workers=0)

    model = build_classifier_model("mobilenet_v3_small", len(ENV_CLASSES), pretrained=True).to(device)

    train_counts = Counter(r["label"] for r in train_records)
    total_train = len(train_records)
    weights = torch.tensor(
        [total_train / (len(ENV_CLASSES) * train_counts[c]) for c in ENV_CLASSES],
        dtype=torch.float32,
        device=device,
    )
    criterion = nn.CrossEntropyLoss(weight=weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)

    output_dir.mkdir(parents=True, exist_ok=True)
    best_val_f1 = -1.0
    best_val = {}
    history = []

    for epoch in range(1, epochs + 1):
        model.train()
        running_loss = 0.0
        for inputs, targets in train_loader:
            inputs, targets = inputs.to(device), targets.to(device)
            optimizer.zero_grad()
            logits = model(inputs)
            loss = criterion(logits, targets)
            loss.backward()
            optimizer.step()
            running_loss += loss.item() * inputs.size(0)
        scheduler.step()

        train_loss = running_loss / len(train_ds)
        model.eval()
        val_preds, val_targets = [], []
        with torch.no_grad():
            for inputs, targets in val_loader:
                logits = model(inputs.to(device))
                val_preds.extend(logits.argmax(dim=1).cpu().tolist())
                val_targets.extend(targets.tolist())

        val_acc = accuracy_score(val_targets, val_preds)
        val_f1 = f1_score(val_targets, val_preds, average="macro", zero_division=0)
        history.append(
            {
                "epoch": epoch,
                "train_loss": round(train_loss, 4),
                "val_accuracy": round(val_acc, 4),
                "val_macro_f1": round(val_f1, 4),
            }
        )
        print(
            f"Epoch {epoch}/{epochs} | train_loss={train_loss:.4f} | "
            f"val_acc={val_acc:.4f} | val_macro_f1={val_f1:.4f}",
            flush=True,
        )

        if val_f1 >= best_val_f1:
            best_val_f1 = val_f1
            best_val = {
                "epoch": epoch,
                "val_accuracy": round(val_acc, 4),
                "val_macro_f1": round(val_f1, 4),
            }
            torch.save(
                {
                    "backbone": "mobilenet_v3_small",
                    "model_version": MODEL_VERSION,
                    "dataset_version": DATASET_VERSION,
                    "num_classes": len(ENV_CLASSES),
                    "state_dict": model.state_dict(),
                },
                output_dir / "model.pt",
            )

    # Evaluate best checkpoint on held-out test set
    ckpt = torch.load(output_dir / "model.pt", map_location=device, weights_only=True)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    test_preds, test_targets = [], []
    low_conf_count = 0
    with torch.no_grad():
        for inputs, targets in test_loader:
            probs = torch.softmax(model(inputs.to(device)), dim=1)
            top_probs, preds = torch.max(probs, dim=1)
            for p in top_probs.cpu().tolist():
                if p < confidence_threshold:
                    low_conf_count += 1
            test_preds.extend(preds.cpu().tolist())
            test_targets.extend(targets.tolist())

    test_acc = accuracy_score(test_targets, test_preds)
    test_f1 = f1_score(test_targets, test_preds, average="macro", zero_division=0)
    cls_report = classification_report(
        test_targets,
        test_preds,
        labels=list(range(len(ENV_CLASSES))),
        target_names=ENV_CLASSES,
        output_dict=True,
        zero_division=0,
    )
    cm = confusion_matrix(test_targets, test_preds, labels=list(range(len(ENV_CLASSES))))
    rates = compute_fpr_fnr(cm, ENV_CLASSES)

    (output_dir / "class_mapping.json").write_text(
        json.dumps({"index_to_label": index_to_label, "label_to_index": label_to_index}, indent=2),
        encoding="utf-8",
    )
    (output_dir / "preprocessing_config.json").write_text(
        json.dumps(
            {
                "image_size": image_size,
                "mean": IMAGENET_MEAN,
                "std": IMAGENET_STD,
                "confidence_threshold": confidence_threshold,
                "min_dimension": 64,
                "min_luma_std": 8.0,
                "min_luma_mean": 8.0,
                "max_luma_mean": 248.0,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    training_cfg = {
        "backbone": "mobilenet_v3_small",
        "model_version": MODEL_VERSION,
        "dataset_version": DATASET_VERSION,
        "epochs": epochs,
        "batch_size": batch_size,
        "learning_rate": lr,
        "image_size": image_size,
        "seed": seed,
        "device": str(device),
        "train_counts": dict(train_counts),
        "val_counts": dict(Counter(r["label"] for r in val_records)),
        "test_counts": dict(Counter(r["label"] for r in test_records)),
        "best_validation": best_val,
        "history": history,
    }
    (output_dir / "training_config.json").write_text(
        json.dumps(training_cfg, indent=2), encoding="utf-8"
    )

    eval_report = {
        "model_version": MODEL_VERSION,
        "dataset_version": DATASET_VERSION,
        "test_total": len(test_records),
        "test_accuracy": round(float(test_acc), 4),
        "test_macro_f1": round(float(test_f1), 4),
        "classification_report": cls_report,
        "fpr_fnr": rates,
        "confusion_matrix_labels": ENV_CLASSES,
        "confusion_matrix": cm.tolist(),
        "confidence_threshold": confidence_threshold,
        "low_confidence_count": low_conf_count,
        "experimental_zero_shot_categories": [
            "Dead animal / suspected animal carcass (CLIP + COCO, requires human verification)",
            "Chemical spill / oil spill / medical waste / visible smoke or vapor (CLIP zero-shot, requires urgent verification)",
            "Private indoor vs public location classification (COCO indoor-furniture + CLIP, requires human verification when uncertain)",
        ],
    }
    (output_dir / "evaluation_report.json").write_text(
        json.dumps(eval_report, indent=2), encoding="utf-8"
    )
    return eval_report


def main() -> int:
    backend_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--splits-file", type=Path, default=backend_dir / "datasets" / "prepared_env" / "splits.json"
    )
    parser.add_argument("--output-dir", type=Path, default=backend_dir / "models" / "waste_env_v1")
    parser.add_argument("--image-size", type=int, default=224)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--lr", type=float, default=4e-4)
    parser.add_argument("--confidence-threshold", type=float, default=0.45)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    report = train_and_evaluate(
        args.splits_file,
        args.output_dir,
        args.image_size,
        args.batch_size,
        args.epochs,
        args.lr,
        args.confidence_threshold,
        args.seed,
    )
    print(json.dumps({k: report[k] for k in ("model_version", "test_total", "test_accuracy", "test_macro_f1", "fpr_fnr", "confusion_matrix")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
