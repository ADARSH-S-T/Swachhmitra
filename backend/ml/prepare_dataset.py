"""Dataset inspection, validation, near-duplicate grouping, and split generation.

Usage (from backend/):
    python -m ml.prepare_dataset
"""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import random
import sys
from PIL import Image, UnidentifiedImageError

from app.services.storage_service import compute_dhash
from ml.constants import CANONICAL_CLASSES, SUPPORTED_IMAGE_EXTENSIONS, normalize_label


class InsufficientDatasetError(RuntimeError):
    """Raised when raw dataset is missing, unlabeled, or too small for training."""


def _hamming_distance_hex(hex_a: str, hex_b: str) -> int:
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_documentation_and_licenses(raw_dir: Path) -> dict:
    """Inspect dataset directory for documentation and license files."""
    doc_files = []
    license_files = []
    for item in raw_dir.iterdir():
        if not item.is_file():
            continue
        lower = item.name.lower()
        if "license" in lower or "licence" in lower or "copying" in lower:
            license_files.append(item.name)
        elif lower.endswith((".md", ".txt")) and lower != "labels.csv":
            doc_files.append(item.name)
    return {"documentation_files": sorted(doc_files), "license_files": sorted(license_files)}


def collect_raw_records(raw_dir: Path) -> tuple[list[dict], list[str]]:
    """Collect image records from labels.csv or class subfolders without inventing labels."""
    if not raw_dir.exists():
        raise InsufficientDatasetError(
            f"Raw dataset directory not found: {raw_dir}. "
            "Create it and place labeled bin-fill images in class subfolders or labels.csv."
        )

    csv_path = raw_dir / "labels.csv"
    records = []
    skipped_unrecognized = []

    if csv_path.is_file():
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames or "filepath" not in reader.fieldnames or "label" not in reader.fieldnames:
                raise InsufficientDatasetError(
                    "labels.csv must contain at least 'filepath' and 'label' columns."
                )
            for row in reader:
                rel = (row.get("filepath") or "").strip()
                raw_label = (row.get("label") or "").strip()
                canonical = normalize_label(raw_label)
                if not canonical:
                    skipped_unrecognized.append(f"{rel}: unrecognized label '{raw_label}'")
                    continue
                img_path = (raw_dir / rel).resolve()
                if not img_path.is_file():
                    skipped_unrecognized.append(f"{rel}: file not found")
                    continue
                records.append(
                    {
                        "path": img_path,
                        "label": canonical,
                        "scene_id": (row.get("scene_id") or "").strip() or None,
                    }
                )
    else:
        for subdir in sorted(raw_dir.iterdir()):
            if not subdir.is_dir():
                continue
            canonical = normalize_label(subdir.name)
            if not canonical:
                skipped_unrecognized.append(f"Folder '{subdir.name}' is not a valid bin-fill class")
                continue
            for img_path in sorted(subdir.rglob("*")):
                if not img_path.is_file():
                    continue
                if img_path.name == ".gitkeep":
                    continue
                if img_path.suffix.lower() not in SUPPORTED_IMAGE_EXTENSIONS:
                    skipped_unrecognized.append(f"{img_path.name}: unsupported extension")
                    continue
                records.append({"path": img_path.resolve(), "label": canonical, "scene_id": None})

    return records, skipped_unrecognized


def validate_and_fingerprint_images(
    records: list[dict], min_dimension: int = 64
) -> tuple[list[dict], list[str]]:
    """Verify image integrity, minimum resolution, SHA-256, and perceptual dHash."""
    valid = []
    rejected = []
    seen_sha256 = set()

    for rec in records:
        path: Path = rec["path"]
        try:
            with Image.open(path) as img:
                img.verify()
            with Image.open(path) as img:
                width, height = img.size
                if width < min_dimension or height < min_dimension:
                    rejected.append(
                        f"{path.name}: resolution {width}x{height} below minimum {min_dimension}px"
                    )
                    continue
                dhash = compute_dhash(img)
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            rejected.append(f"{path.name}: invalid/corrupt image ({exc})")
            continue

        file_hash = _sha256_file(path)
        if file_hash in seen_sha256:
            rejected.append(f"{path.name}: exact SHA-256 duplicate skipped")
            continue
        seen_sha256.add(file_hash)

        valid.append(
            {
                "filepath": path.as_posix(),
                "label": rec["label"],
                "scene_id": rec["scene_id"],
                "width": width,
                "height": height,
                "sha256": file_hash,
                "dhash": dhash,
            }
        )

    return valid, rejected


def assign_leakage_safe_groups(records: list[dict], max_dhash_distance: int = 6) -> list[dict]:
    """Group images sharing scene_id or near-identical dHash so they stay in the same split."""
    n = len(records)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    scene_first_idx = {}
    for i, rec in enumerate(records):
        sid = rec.get("scene_id")
        if sid:
            if sid in scene_first_idx:
                union(scene_first_idx[sid], i)
            else:
                scene_first_idx[sid] = i

    # Cluster visually near-duplicate images (same bin/burst photos)
    for i in range(n):
        for j in range(i + 1, n):
            if _hamming_distance_hex(records[i]["dhash"], records[j]["dhash"]) <= max_dhash_distance:
                union(i, j)

    for i, rec in enumerate(records):
        rec["group_id"] = f"grp_{find(i)}"
    return records


def stratified_group_split(
    records: list[dict],
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
) -> dict[str, list[dict]]:
    """Split grouped records into train, val, and test without group leakage."""
    rng = random.Random(seed)
    groups = defaultdict(list)
    for rec in records:
        groups[rec["group_id"]].append(rec)

    # Sort groups by dominant class so each class distributes proportionally
    class_to_groups = defaultdict(list)
    for gid, items in groups.items():
        majority_label = Counter(item["label"] for item in items).most_common(1)[0][0]
        class_to_groups[majority_label].append((gid, items))

    splits = {"train": [], "val": [], "test": []}
    for label in CANONICAL_CLASSES:
        grp_list = class_to_groups.get(label, [])
        rng.shuffle(grp_list)
        total_items = sum(len(items) for _, items in grp_list)
        target_test = max(1, round(total_items * test_ratio)) if len(grp_list) >= 3 else 0
        target_val = max(1, round(total_items * val_ratio)) if len(grp_list) >= 3 else 0

        test_count = 0
        val_count = 0
        for idx, (_gid, items) in enumerate(grp_list):
            # Ensure at least one group stays in train
            remaining_groups = len(grp_list) - idx
            if test_count < target_test and remaining_groups > 2:
                splits["test"].extend(items)
                test_count += len(items)
            elif val_count < target_val and remaining_groups > 1:
                splits["val"].extend(items)
                val_count += len(items)
            else:
                splits["train"].extend(items)

    return splits


def prepare_dataset(
    raw_dir: Path,
    output_dir: Path,
    min_per_class: int = 10,
    min_dimension: int = 64,
    max_dhash_distance: int = 6,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
) -> dict:
    """Validate raw dataset, detect sufficiency, and save train/val/test splits."""
    docs_info = inspect_documentation_and_licenses(raw_dir) if raw_dir.exists() else {}
    raw_records, skipped_raw = collect_raw_records(raw_dir)
    valid_records, rejected_images = validate_and_fingerprint_images(
        raw_records, min_dimension=min_dimension
    )

    class_counts = {cls: 0 for cls in CANONICAL_CLASSES}
    for rec in valid_records:
        class_counts[rec["label"]] += 1

    insufficient_classes = [
        f"{cls}: {count} found (minimum required: {min_per_class})"
        for cls, count in class_counts.items()
        if count < min_per_class
    ]
    if not valid_records or insufficient_classes:
        raise InsufficientDatasetError(
            "Dataset is missing or insufficient for reliable training.\n"
            f"Raw directory: {raw_dir}\n"
            f"Valid image counts per class: {class_counts}\n"
            f"Deficits:\n  - " + "\n  - ".join(insufficient_classes or ["No valid images found"])
        )

    grouped = assign_leakage_safe_groups(valid_records, max_dhash_distance=max_dhash_distance)
    splits = stratified_group_split(
        grouped, val_ratio=val_ratio, test_ratio=test_ratio, seed=seed
    )

    # Verify every split has all classes
    for split_name in ("train", "val", "test"):
        split_counts = Counter(item["label"] for item in splits[split_name])
        missing_in_split = [cls for cls in CANONICAL_CLASSES if split_counts[cls] == 0]
        if missing_in_split:
            raise InsufficientDatasetError(
                f"After group-safe splitting, '{split_name}' split is missing classes: "
                f"{missing_in_split}. Add more distinct scenes/images per class."
            )

    summary = {
        "raw_dir": raw_dir.as_posix(),
        "documentation": docs_info,
        "total_valid_images": len(valid_records),
        "total_unique_groups": len({r["group_id"] for r in grouped}),
        "class_counts": class_counts,
        "split_counts": {
            name: {cls: sum(1 for r in items if r["label"] == cls) for cls in CANONICAL_CLASSES}
            for name, items in splits.items()
        },
        "skipped_raw_count": len(skipped_raw),
        "rejected_images_count": len(rejected_images),
        "skipped_raw_samples": skipped_raw[:25],
        "rejected_image_samples": rejected_images[:25],
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    with open(output_dir / "splits.json", "w", encoding="utf-8") as f:
        json.dump(splits, f, indent=2)
    with open(output_dir / "dataset_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return summary


def main() -> int:
    backend_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Prepare labeled bin-fill dataset splits.")
    parser.add_argument("--raw-dir", type=Path, default=backend_dir / "datasets" / "raw")
    parser.add_argument("--output-dir", type=Path, default=backend_dir / "datasets" / "prepared")
    parser.add_argument("--min-per-class", type=int, default=10)
    parser.add_argument("--min-dimension", type=int, default=64)
    parser.add_argument("--max-dhash-distance", type=int, default=6)
    parser.add_argument("--val-ratio", type=float, default=0.15)
    parser.add_argument("--test-ratio", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    try:
        summary = prepare_dataset(
            raw_dir=args.raw_dir,
            output_dir=args.output_dir,
            min_per_class=args.min_per_class,
            min_dimension=args.min_dimension,
            max_dhash_distance=args.max_dhash_distance,
            val_ratio=args.val_ratio,
            test_ratio=args.test_ratio,
            seed=args.seed,
        )
    except InsufficientDatasetError as exc:
        print(f"[DATASET ERROR] {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, indent=2))
    print(f"Prepared splits saved to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
