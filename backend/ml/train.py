"""Transfer-learning training script for waste bin fill-level classification.

Usage (from backend/):
    python -m ml.train
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import sys
import numpy as np
from PIL import Image
from sklearn.metrics import accuracy_score, f1_score
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

from ml.constants import CANONICAL_CLASSES
from ml.modeling import (
    IMAGENET_MEAN,
    IMAGENET_STD,
    SUPPORTED_BACKBONES,
    build_classifier_model,
    build_eval_transform,
    build_train_transform,
)


class SplitImageDataset(Dataset):
    def __init__(self, records: list[dict], label_to_index: dict[str, int], transform):
        self.records = records
        self.label_to_index = label_to_index
        self.transform = transform

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, idx: int):
        rec = self.records[idx]
        with Image.open(rec["filepath"]) as img:
            rgb = img.convert("RGB")
            tensor = self.transform(rgb)
        target = self.label_to_index[rec["label"]]
        return tensor, target


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def run_training(args) -> dict:
    splits_path: Path = args.splits_file
    if not splits_path.is_file():
        raise FileNotFoundError(
            f"Prepared splits file not found: {splits_path}. "
            "Run 'python -m ml.prepare_dataset' first with labeled images in backend/datasets/raw/."
        )

    with open(splits_path, "r", encoding="utf-8") as f:
        splits = json.load(f)

    train_records = splits.get("train", [])
    val_records = splits.get("val", [])
    if not train_records or not val_records:
        raise ValueError("Prepared splits must contain non-empty 'train' and 'val' sets.")

    label_to_index = {label: idx for idx, label in enumerate(CANONICAL_CLASSES)}
    index_to_label = {str(idx): label for idx, label in enumerate(CANONICAL_CLASSES)}

    train_counts = Counter(r["label"] for r in train_records)
    val_counts = Counter(r["label"] for r in val_records)
    for cls in CANONICAL_CLASSES:
        if train_counts[cls] == 0 or val_counts[cls] == 0:
            raise ValueError(
                f"Insufficient data: class '{cls}' has {train_counts[cls]} train and "
                f"{val_counts[cls]} val samples."
            )

    set_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    train_ds = SplitImageDataset(
        train_records, label_to_index, build_train_transform(args.image_size)
    )
    val_ds = SplitImageDataset(
        val_records, label_to_index, build_eval_transform(args.image_size)
    )

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False)

    model = build_classifier_model(
        backbone=args.backbone, num_classes=len(CANONICAL_CLASSES), pretrained=True
    ).to(device)

    # Inverse-frequency class weights to handle modest class imbalance
    total_train = len(train_records)
    weights = torch.tensor(
        [total_train / (len(CANONICAL_CLASSES) * train_counts[cls]) for cls in CANONICAL_CLASSES],
        dtype=torch.float32,
        device=device,
    )
    criterion = nn.CrossEntropyLoss(weight=weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)

    output_dir: Path = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    best_val_f1 = -1.0
    best_metrics = {}
    history = []

    for epoch in range(1, args.epochs + 1):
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

        train_loss = running_loss / len(train_ds)

        model.eval()
        val_preds, val_targets = [], []
        with torch.no_grad():
            for inputs, targets in val_loader:
                inputs = inputs.to(device)
                logits = model(inputs)
                preds = logits.argmax(dim=1).cpu().tolist()
                val_preds.extend(preds)
                val_targets.extend(targets.tolist())

        val_acc = accuracy_score(val_targets, val_preds)
        val_f1 = f1_score(val_targets, val_preds, average="macro", zero_division=0)
        history.append(
            {"epoch": epoch, "train_loss": round(train_loss, 4), "val_acc": round(val_acc, 4), "val_macro_f1": round(val_f1, 4)}
        )
        print(
            f"Epoch {epoch}/{args.epochs} - train_loss: {train_loss:.4f} | "
            f"val_acc: {val_acc:.4f} | val_macro_f1: {val_f1:.4f}"
        )

        if val_f1 >= best_val_f1:
            best_val_f1 = val_f1
            best_metrics = {"epoch": epoch, "val_accuracy": val_acc, "val_macro_f1": val_f1}
            torch.save(
                {"backbone": args.backbone, "num_classes": len(CANONICAL_CLASSES), "state_dict": model.state_dict()},
                output_dir / "model.pt",
            )

    with open(output_dir / "class_mapping.json", "w", encoding="utf-8") as f:
        json.dump(
            {"index_to_label": index_to_label, "label_to_index": label_to_index},
            f,
            indent=2,
        )

    preprocessing_cfg = {
        "image_size": args.image_size,
        "mean": IMAGENET_MEAN,
        "std": IMAGENET_STD,
        "confidence_threshold": args.confidence_threshold,
        "min_dimension": 64,
        "min_luma_std": 8.0,
        "min_luma_mean": 8.0,
        "max_luma_mean": 248.0,
    }
    with open(output_dir / "preprocessing_config.json", "w", encoding="utf-8") as f:
        json.dump(preprocessing_cfg, f, indent=2)

    training_cfg = {
        "backbone": args.backbone,
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "learning_rate": args.lr,
        "image_size": args.image_size,
        "seed": args.seed,
        "device": str(device),
        "train_counts": dict(train_counts),
        "val_counts": dict(val_counts),
        "best_validation": best_metrics,
        "history": history,
    }
    with open(output_dir / "training_config.json", "w", encoding="utf-8") as f:
        json.dump(training_cfg, f, indent=2)

    return training_cfg


def main() -> int:
    backend_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Train bin-fill transfer-learning classifier.")
    parser.add_argument(
        "--splits-file",
        type=Path,
        default=backend_dir / "datasets" / "prepared" / "splits.json",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=backend_dir / "models" / "bin_fill_v1"
    )
    parser.add_argument(
        "--backbone", type=str, default="mobilenet_v3_small", choices=SUPPORTED_BACKBONES
    )
    parser.add_argument("--image-size", type=int, default=224)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--confidence-threshold", type=float, default=0.60)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    try:
        summary = run_training(args)
    except Exception as exc:  # noqa: BLE001
        print(f"[TRAINING ERROR] {exc}", file=sys.stderr)
        return 1

    print("Training complete. Best validation metrics:", json.dumps(summary["best_validation"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
