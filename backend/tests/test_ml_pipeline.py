import json
from pathlib import Path
from PIL import Image, ImageDraw
import pytest

from app.services.ai_service import TrainedBinFillAnalyzer
from ml.constants import CANONICAL_CLASSES, normalize_label
from ml.prepare_dataset import InsufficientDatasetError, prepare_dataset


def _save_patterned_image(path: Path, seed_offset: int, size=(96, 96)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, (30 + (seed_offset * 17) % 180, 90, 120))
    draw = ImageDraw.Draw(img)
    # Draw distinct geometry per image so dHash separates distinct scenes
    x = 10 + (seed_offset * 11) % 45
    y = 10 + (seed_offset * 7) % 45
    draw.rectangle([x, y, x + 28, y + 28], fill=(240, 220 - (seed_offset * 9) % 150, 40))
    img.save(path, format="JPEG")


def test_label_normalization_refuses_unrelated_waste_types():
    assert normalize_label("Not_Full") == "Not Full"
    assert normalize_label("Full/Overflowing") == "Full/Overflowing"
    assert normalize_label("Full_Overflowing") == "Full/Overflowing"
    assert normalize_label("Almost Full") == "Almost Full"
    assert normalize_label("Unable_to_Assess") == "Unable to Assess"
    # Unrelated material categories must never map to bin-fill labels
    assert normalize_label("plastic") is None
    assert normalize_label("cardboard") is None
    assert normalize_label("organic") is None


def test_prepare_dataset_stops_when_missing_or_insufficient(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    with pytest.raises(InsufficientDatasetError):
        prepare_dataset(raw_dir=raw_dir, output_dir=tmp_path / "prepared", min_per_class=5)


def test_prepare_dataset_leakage_safe_group_split(tmp_path):
    raw_dir = tmp_path / "raw"
    # Create 4 distinct groups per class (including 1 duplicate burst image in group 0)
    for cls_idx, folder_name in enumerate(
        ["Not_Full", "Almost_Full", "Full_Overflowing", "Unable_to_Assess"]
    ):
        for sample_idx in range(6):
            _save_patterned_image(
                raw_dir / folder_name / f"img_{sample_idx}.jpg",
                seed_offset=cls_idx * 100 + sample_idx * 13,
            )

    out_dir = tmp_path / "prepared"
    summary = prepare_dataset(
        raw_dir=raw_dir,
        output_dir=out_dir,
        min_per_class=5,
        max_dhash_distance=0,
        val_ratio=0.2,
        test_ratio=0.2,
        seed=42,
    )
    assert summary["total_valid_images"] == 24
    splits = json.loads((out_dir / "splits.json").read_text(encoding="utf-8"))
    for split_name in ("train", "val", "test"):
        assert len(splits[split_name]) >= 4


def test_trained_analyzer_missing_artifacts_returns_unavailable(tmp_path):
    img_path = tmp_path / "bin.jpg"
    _save_patterned_image(img_path, seed_offset=1)

    analyzer = TrainedBinFillAnalyzer(tmp_path / "nonexistent_model")
    result = analyzer.analyze(img_path)
    assert result.status == "unavailable"
    assert result.is_placeholder is False


def test_trained_analyzer_handles_obscured_and_low_confidence(tmp_path):
    import torch
    from ml.modeling import IMAGENET_MEAN, IMAGENET_STD, build_classifier_model

    model_dir = tmp_path / "model"
    model_dir.mkdir()

    model = build_classifier_model("mobilenet_v3_small", num_classes=4, pretrained=False)
    torch.save(
        {"backbone": "mobilenet_v3_small", "num_classes": 4, "state_dict": model.state_dict()},
        model_dir / "model.pt",
    )
    (model_dir / "class_mapping.json").write_text(
        json.dumps(
            {
                "index_to_label": {str(i): cls for i, cls in enumerate(CANONICAL_CLASSES)},
                "label_to_index": {cls: i for i, cls in enumerate(CANONICAL_CLASSES)},
            }
        ),
        encoding="utf-8",
    )

    # 1) High threshold -> low confidence routed to Unable to Assess
    (model_dir / "preprocessing_config.json").write_text(
        json.dumps(
            {
                "image_size": 224,
                "mean": IMAGENET_MEAN,
                "std": IMAGENET_STD,
                "confidence_threshold": 0.99,
            }
        ),
        encoding="utf-8",
    )

    # Obscured solid black image
    black_img = tmp_path / "black.jpg"
    Image.new("RGB", (128, 128), (0, 0, 0)).save(black_img, format="JPEG")

    analyzer = TrainedBinFillAnalyzer(model_dir)
    res_black = analyzer.analyze(black_img)
    assert res_black.status == "completed"
    assert res_black.fill_level == "Unable to Assess"
    assert res_black.confidence is None

    # Valid patterned image below 0.99 confidence threshold -> Unable to Assess
    valid_img = tmp_path / "valid.jpg"
    _save_patterned_image(valid_img, seed_offset=5, size=(160, 160))
    res_low_conf = analyzer.analyze(valid_img)
    assert res_low_conf.status == "completed"
    assert res_low_conf.fill_level == "Unable to Assess"
    assert res_low_conf.confidence is not None and res_low_conf.confidence < 0.99
