"""Evaluate trained bin-fill classifier on the held-out test split.

Usage (from backend/):
    python -m ml.evaluate
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from PIL import Image
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
import torch

from ml.modeling import build_classifier_model, build_eval_transform


def evaluate_model(splits_file: Path, model_dir: Path) -> dict:
    if not splits_file.is_file():
        raise FileNotFoundError(f"Prepared splits file not found: {splits_file}")

    model_file = model_dir / "model.pt"
    mapping_file = model_dir / "class_mapping.json"
    preproc_file = model_dir / "preprocessing_config.json"
    for req in (model_file, mapping_file, preproc_file):
        if not req.is_file():
            raise FileNotFoundError(f"Missing model artifact: {req}. Run 'python -m ml.train' first.")

    with open(splits_file, "r", encoding="utf-8") as f:
        test_records = json.load(f).get("test", [])
    if not test_records:
        raise ValueError("Held-out 'test' split is empty.")

    with open(mapping_file, "r", encoding="utf-8") as f:
        mapping = json.load(f)
    index_to_label = {int(k): v for k, v in mapping["index_to_label"].items()}
    label_to_index = mapping["label_to_index"]
    ordered_labels = [index_to_label[i] for i in range(len(index_to_label))]

    with open(preproc_file, "r", encoding="utf-8") as f:
        preproc = json.load(f)

    checkpoint = torch.load(model_file, map_location="cpu", weights_only=True)
    model = build_classifier_model(
        backbone=checkpoint["backbone"],
        num_classes=checkpoint["num_classes"],
        pretrained=False,
    )
    model.load_state_dict(checkpoint["state_dict"])
    model.eval()

    transform = build_eval_transform(
        image_size=preproc["image_size"], mean=preproc["mean"], std=preproc["std"]
    )
    conf_threshold = float(preproc.get("confidence_threshold", 0.60))

    y_true = []
    y_pred = []
    thresholded_unable_count = 0

    with torch.no_grad():
        for rec in test_records:
            with Image.open(rec["filepath"]) as img:
                tensor = transform(img.convert("RGB")).unsqueeze(0)
            probs = torch.softmax(model(tensor), dim=1)[0]
            top_prob, top_idx = torch.max(probs, dim=0)
            y_true.append(label_to_index[rec["label"]])
            y_pred.append(int(top_idx.item()))
            if float(top_prob.item()) < conf_threshold:
                thresholded_unable_count += 1

    acc = accuracy_score(y_true, y_pred)
    report_dict = classification_report(
        y_true,
        y_pred,
        labels=list(range(len(ordered_labels))),
        target_names=ordered_labels,
        output_dict=True,
        zero_division=0,
    )
    report_text = classification_report(
        y_true,
        y_pred,
        labels=list(range(len(ordered_labels))),
        target_names=ordered_labels,
        zero_division=0,
    )
    cm = confusion_matrix(y_true, y_pred, labels=list(range(len(ordered_labels)))).tolist()

    result = {
        "test_total": len(test_records),
        "test_class_counts": dict(Counter(r["label"] for r in test_records)),
        "accuracy": round(float(acc), 4),
        "classification_report": report_dict,
        "confusion_matrix_labels": ordered_labels,
        "confusion_matrix": cm,
        "confidence_threshold": conf_threshold,
        "low_confidence_routed_to_unable_to_assess": thresholded_unable_count,
    }

    with open(model_dir / "evaluation_report.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    print("=== Held-Out Test Set Evaluation ===")
    print("Class counts:", result["test_class_counts"])
    print(f"Overall Accuracy: {result['accuracy']:.4f}")
    print("\nPer-class Precision / Recall / F1:")
    print(report_text)
    print("Confusion Matrix (rows=true, cols=pred):", ordered_labels)
    for label, row in zip(ordered_labels, cm):
        print(f"  {label}: {row}")
    print(
        f"\nSamples below confidence threshold ({conf_threshold:.2f}) -> Unable to Assess: "
        f"{thresholded_unable_count}/{len(test_records)}"
    )
    return result


def main() -> int:
    backend_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Evaluate trained model on held-out test split.")
    parser.add_argument(
        "--splits-file",
        type=Path,
        default=backend_dir / "datasets" / "prepared" / "splits.json",
    )
    parser.add_argument(
        "--model-dir", type=Path, default=backend_dir / "models" / "bin_fill_v1"
    )
    args = parser.parse_args()

    try:
        evaluate_model(args.splits_file, args.model_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"[EVALUATION ERROR] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
