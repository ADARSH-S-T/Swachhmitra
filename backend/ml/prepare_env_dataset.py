"""Prepare balanced, leakage-safe train/val/test splits for the Environmental Waste Classifier.

Sources (all open-licensed & verified):
- garythung/trashnet (MIT): cardboard, glass, metal, paper, plastic, trash
- dmedhi/garbage-image-classification-detection (CC-BY-4.0): Cardboard, Glass, Metal, Paper, Plastic, Trash, Garbage
- Akhila-9849/Garbage_Bin_overflow_images (CC-BY-4.0): overflowing public bins
- akirsch1/waste-bin-dataset (CC-BY-SA-4.0): real/full bins
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import io
import json
from pathlib import Path
import random
from PIL import Image, ImageOps, UnidentifiedImageError
import pyarrow.parquet as pq

from app.services.storage_service import compute_dhash
from ml.prepare_dataset import assign_leakage_safe_groups

ENV_CLASSES = [
    "Overflowing Public Dustbin",
    "Plastic Waste",
    "Paper and Cardboard Waste",
    "Metal and Glass Recyclables",
    "Mixed Garbage",
]

DATASET_VERSION = "waste_env_ds_v1"

TRASHNET_MAP = {
    "plastic": "Plastic Waste",
    "paper": "Paper and Cardboard Waste",
    "cardboard": "Paper and Cardboard Waste",
    "metal": "Metal and Glass Recyclables",
    "glass": "Metal and Glass Recyclables",
    "trash": "Mixed Garbage",
}

DMEDHI_MAP = {
    "Plastic": "Plastic Waste",
    "Paper": "Paper and Cardboard Waste",
    "Cardboard": "Paper and Cardboard Waste",
    "Metal": "Metal and Glass Recyclables",
    "Glass": "Metal and Glass Recyclables",
    "Trash": "Mixed Garbage",
    "Garbage": "Mixed Garbage",
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _validate_and_record(path: Path, label: str, source: str, license_name: str, seen_sha: set[str]) -> dict | None:
    try:
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            img.load()
            rgb = ImageOps.exif_transpose(img).convert("RGB")
            w, h = rgb.size
            if w < 64 or h < 64:
                return None
            sha = _sha256_bytes(rgb.tobytes())
            if sha in seen_sha:
                return None
            seen_sha.add(sha)
            dhash = compute_dhash(rgb)
    except (UnidentifiedImageError, OSError, ValueError):
        return None

    return {
        "filepath": path.resolve().as_posix(),
        "label": label,
        "source": source,
        "license": license_name,
        "sha256": sha,
        "dhash": dhash,
        "width": w,
        "height": h,
    }


def _extract_dmedhi_parquet(dm_dir: Path) -> list[tuple[Path, str, str]]:
    """Extract parquet images cleanly once into dmedhi__garbage/extracted."""
    out_root = dm_dir / "extracted"
    manifest_file = out_root / "_extracted_index.json"
    if manifest_file.is_file():
        return [(Path(r["path"]), r["label"], r["orig"]) for r in json.loads(manifest_file.read_text(encoding="utf-8"))]

    out_root.mkdir(parents=True, exist_ok=True)
    extracted = []
    idx = 0
    for split_file in ("data/train-00000-of-00001.parquet", "data/validation-00000-of-00001.parquet"):
        pq_path = dm_dir / split_file
        if not pq_path.is_file():
            continue
        table = pq.read_table(pq_path, columns=["image", "class_name"])
        images_col = table["image"].to_pylist()
        classes_col = table["class_name"].to_pylist()
        for img_obj, cls_name in zip(images_col, classes_col):
            mapped = DMEDHI_MAP.get(cls_name)
            if not mapped or not isinstance(img_obj, dict) or not img_obj.get("bytes"):
                continue
            img_bytes = img_obj["bytes"]
            save_path = out_root / f"dmedhi_{idx:05d}.jpg"
            try:
                with Image.open(io.BytesIO(img_bytes)) as im:
                    im.convert("RGB").save(save_path, format="JPEG", quality=92)
                extracted.append((save_path, mapped, cls_name))
                idx += 1
            except (UnidentifiedImageError, OSError):
                continue

    manifest_file.write_text(
        json.dumps([{"path": p.as_posix(), "label": lbl, "orig": o} for p, lbl, o in extracted]),
        encoding="utf-8",
    )
    return extracted


def prepare_env_dataset(
    sources_dir: Path,
    output_dir: Path,
    max_overflow_samples: int = 1100,
    seed: int = 42,
) -> dict:
    seen_sha: set[str] = set()
    records: list[dict] = []

    # 1. TrashNet (MIT)
    tn_root = sources_dir / "garythung__trashnet" / "extracted" / "dataset-resized"
    if tn_root.is_dir():
        for cls_dir in sorted(tn_root.iterdir()):
            if not cls_dir.is_dir():
                continue
            mapped = TRASHNET_MAP.get(cls_dir.name.lower())
            if not mapped:
                continue
            for img_path in sorted(cls_dir.iterdir()):
                if not img_path.is_file() or img_path.name.startswith("._"):
                    continue
                rec = _validate_and_record(img_path, mapped, "garythung/trashnet", "MIT", seen_sha)
                if rec:
                    records.append(rec)

    # 2. dmedhi/garbage-image-classification-detection (CC-BY-4.0)
    dm_dir = sources_dir / "dmedhi__garbage"
    if dm_dir.is_dir():
        for img_path, mapped, _orig in _extract_dmedhi_parquet(dm_dir):
            rec = _validate_and_record(
                img_path, mapped, "dmedhi/garbage-image-classification-detection", "CC-BY-4.0", seen_sha
            )
            if rec:
                records.append(rec)

    # 3. Overflowing bins: akirsch1 real/full (CC-BY-SA-4.0) + Akhila-9849 (CC-BY-4.0)
    overflow_records: list[dict] = []
    ak_full = sources_dir / "akirsch1__waste-bin-dataset" / "real" / "full"
    if ak_full.is_dir():
        for img_path in sorted(ak_full.iterdir()):
            if img_path.is_file():
                rec = _validate_and_record(
                    img_path, "Overflowing Public Dustbin", "akirsch1/waste-bin-dataset", "CC-BY-SA-4.0", seen_sha
                )
                if rec:
                    overflow_records.append(rec)

    akh_dir = sources_dir / "Akhila-9849__Garbage_Bin_overflow_images"
    if akh_dir.is_dir():
        for img_path in sorted(akh_dir.iterdir()):
            if img_path.is_file() and img_path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                rec = _validate_and_record(
                    img_path,
                    "Overflowing Public Dustbin",
                    "Akhila-9849/Garbage_Bin_overflow_images",
                    "CC-BY-4.0",
                    seen_sha,
                )
                if rec:
                    overflow_records.append(rec)

    # Group near-duplicates BEFORE capping Overflowing Public Dustbin so diverse scenes are kept
    rng = random.Random(seed)
    overflow_grouped = assign_leakage_safe_groups(overflow_records, max_dhash_distance=6)
    overflow_by_group = defaultdict(list)
    for r in overflow_grouped:
        overflow_by_group[r["group_id"]].append(r)
    ov_groups = list(overflow_by_group.values())
    rng.shuffle(ov_groups)
    selected_overflow = []
    for grp in ov_groups:
        selected_overflow.extend(grp)
        if len(selected_overflow) >= max_overflow_samples:
            break
    records.extend(selected_overflow)

    # Group ALL records by dHash to prevent any near-duplicate split leakage
    grouped = assign_leakage_safe_groups(records, max_dhash_distance=6)

    class_to_groups = defaultdict(list)
    groups_map = defaultdict(list)
    for rec in grouped:
        groups_map[rec["group_id"]].append(rec)
    for gid, items in groups_map.items():
        maj = Counter(i["label"] for i in items).most_common(1)[0][0]
        class_to_groups[maj].append(items)

    splits = {"train": [], "val": [], "test": []}
    for cls in ENV_CLASSES:
        grp_list = class_to_groups.get(cls, [])
        rng.shuffle(grp_list)
        total = sum(len(g) for g in grp_list)
        target_test = max(1, round(total * 0.15))
        target_val = max(1, round(total * 0.15))
        t_cnt = v_cnt = 0
        for idx, g_items in enumerate(grp_list):
            rem = len(grp_list) - idx
            if t_cnt < target_test and rem > 2:
                splits["test"].extend(g_items)
                t_cnt += len(g_items)
            elif v_cnt < target_val and rem > 1:
                splits["val"].extend(g_items)
                v_cnt += len(g_items)
            else:
                splits["train"].extend(g_items)

    summary = {
        "dataset_version": DATASET_VERSION,
        "classes": ENV_CLASSES,
        "total_images": len(grouped),
        "total_unique_groups": len(groups_map),
        "source_counts": dict(Counter(r["source"] for r in grouped)),
        "license_counts": dict(Counter(r["license"] for r in grouped)),
        "class_counts": dict(Counter(r["label"] for r in grouped)),
        "split_counts": {
            s: dict(Counter(r["label"] for r in items)) for s, items in splits.items()
        },
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "splits.json").write_text(json.dumps(splits, indent=2), encoding="utf-8")
    (output_dir / "dataset_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    backend_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--sources-dir", type=Path, default=backend_dir / "datasets" / "sources")
    parser.add_argument("--output-dir", type=Path, default=backend_dir / "datasets" / "prepared_env")
    parser.add_argument("--max-overflow-samples", type=int, default=1100)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    summary = prepare_env_dataset(
        args.sources_dir, args.output_dir, args.max_overflow_samples, args.seed
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
