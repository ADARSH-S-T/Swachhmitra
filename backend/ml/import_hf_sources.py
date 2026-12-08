"""Download, inspect, and strictly filter requested Hugging Face datasets into backend/datasets/raw/.

Preserves original downloads in backend/datasets/sources/ and writes a provenance manifest
and detailed inspection report without starting training.
"""

import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import tarfile
from PIL import Image, ImageFile, UnidentifiedImageError
from huggingface_hub import snapshot_download

from app.services.storage_service import compute_dhash
from ml.constants import SUPPORTED_IMAGE_EXTENSIONS

# Ensure Pillow checks full image decode (detects truncated/corrupt files)
ImageFile.LOAD_TRUNCATED_IMAGES = False

TARGET_CLASSES = ("Not_Full", "Almost_Full", "Full_Overflowing", "Unable_to_Assess")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sanitize_stem(stem: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")
    return (cleaned[:40] or "img")


def _validate_image(path: Path) -> tuple[bool, int | None, int | None, str | None, str | None]:
    """Verify image readability, full decode, dimensions, and dHash."""
    try:
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            img.load()
            w, h = img.size
            if w < 16 or h < 16:
                return False, w, h, None, f"Too small ({w}x{h})"
            dhash = compute_dhash(img)
        return True, w, h, dhash, None
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        return False, None, None, None, str(exc)


def _copy_if_valid(
    src_path: Path,
    rel_label_path: str,
    target_class: str,
    source_dataset: str,
    source_slug: str,
    original_label: str,
    license_name: str,
    raw_dir: Path,
    seen_sha256: set[str],
    manifest_rows: list[dict],
    stats: dict,
) -> None:
    stats["inspected"] += 1
    ext = src_path.suffix.lower()
    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        stats["skipped"]["unsupported_extension"] = (
            stats["skipped"].get("unsupported_extension", 0) + 1
        )
        return

    ok, width, height, dhash, err = _validate_image(src_path)
    if not ok:
        stats["corrupt"] += 1
        stats["corrupt_samples"].append(f"{rel_label_path}: {err}")
        return

    sha = _sha256_file(src_path)
    if sha in seen_sha256:
        stats["duplicates_exact"] += 1
        return
    seen_sha256.add(sha)

    safe_name = f"{source_slug}__{sha[:12]}__{_sanitize_stem(src_path.stem)}{ext}"
    dest_path = raw_dir / target_class / safe_name
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_path, dest_path)

    stats["copied_by_class"][target_class] = stats["copied_by_class"].get(target_class, 0) + 1
    manifest_rows.append(
        {
            "copied_path": f"{target_class}/{safe_name}",
            "target_class": target_class,
            "source_dataset": source_dataset,
            "original_relative_path": rel_label_path,
            "original_label": original_label,
            "sha256": sha,
            "dhash": dhash,
            "width": width,
            "height": height,
            "license": license_name,
        }
    )


def main() -> int:
    backend_dir = Path(__file__).resolve().parent.parent
    sources_dir = backend_dir / "datasets" / "sources"
    raw_dir = backend_dir / "datasets" / "raw"
    sources_dir.mkdir(parents=True, exist_ok=True)
    for cls in TARGET_CLASSES:
        (raw_dir / cls).mkdir(parents=True, exist_ok=True)

    seen_sha256: set[str] = set()
    manifest_rows: list[dict] = []
    report: dict = {"sources": {}, "totals_copied": {c: 0 for c in TARGET_CLASSES}}

    # 1. Download all three official public Hugging Face repositories
    repo_specs = [
        ("akirsch1/waste-bin-dataset", "akirsch1__waste-bin-dataset"),
        ("Akhila-9849/Garbage_Bin_overflow_images", "Akhila-9849__Garbage_Bin_overflow_images"),
        ("UniqueData/outdoor_garbage", "UniqueData__outdoor_garbage"),
    ]
    downloaded_paths: dict[str, Path] = {}
    for repo_id, folder_name in repo_specs:
        target_src = sources_dir / folder_name
        print(f"Downloading {repo_id} -> {target_src} ...")
        local_path = Path(
            snapshot_download(
                repo_id=repo_id,
                repo_type="dataset",
                local_dir=str(target_src),
            )
        )
        downloaded_paths[repo_id] = local_path

    # 2. Process akirsch1/waste-bin-dataset (CC-BY-SA-4.0)
    ak_dir = downloaded_paths["akirsch1/waste-bin-dataset"]
    ak_stats = {
        "download_status": "downloaded",
        "license": "CC-BY-SA-4.0 (requires attribution & ShareAlike for derivatives)",
        "inspected": 0,
        "copied_by_class": {},
        "corrupt": 0,
        "corrupt_samples": [],
        "duplicates_exact": 0,
        "skipped": {},
        "uncertain_mappings": [],
    }
    for sub_path in sorted(ak_dir.rglob("*")):
        if not sub_path.is_file():
            continue
        rel = sub_path.relative_to(ak_dir).as_posix()
        parts = rel.split("/")
        if parts[0] == "simulated" and len(parts) >= 3:
            ak_stats["inspected"] += 1
            ak_stats["skipped"]["simulated_unity_images_excluded"] = (
                ak_stats["skipped"].get("simulated_unity_images_excluded", 0) + 1
            )
            continue
        if parts[0] == "real" and len(parts) >= 3:
            orig_label = parts[1]
            if orig_label == "empty":
                _copy_if_valid(
                    sub_path,
                    rel,
                    "Not_Full",
                    "akirsch1/waste-bin-dataset",
                    "akirsch1",
                    "real/empty",
                    "CC-BY-SA-4.0",
                    raw_dir,
                    seen_sha256,
                    manifest_rows,
                    ak_stats,
                )
            elif orig_label == "full":
                _copy_if_valid(
                    sub_path,
                    rel,
                    "Full_Overflowing",
                    "akirsch1/waste-bin-dataset",
                    "akirsch1",
                    "real/full",
                    "CC-BY-SA-4.0",
                    raw_dir,
                    seen_sha256,
                    manifest_rows,
                    ak_stats,
                )
            elif orig_label == "halffull":
                ak_stats["inspected"] += 1
                ak_stats["skipped"]["real_halffull_uncertain_mapping"] = (
                    ak_stats["skipped"].get("real_halffull_uncertain_mapping", 0) + 1
                )
    ak_stats["uncertain_mappings"].append(
        "real/halffull (33 images) skipped: 'Half-full' (~50% full) does not reliably match "
        "'Almost_Full' (waste close to the top) or 'Not_Full' without visual re-labeling."
    )
    report["sources"]["akirsch1/waste-bin-dataset"] = ak_stats

    # 3. Process Akhila-9849/Garbage_Bin_overflow_images (CC-BY-4.0)
    akh_dir = downloaded_paths["Akhila-9849/Garbage_Bin_overflow_images"]
    akh_stats = {
        "download_status": "downloaded",
        "license": "CC-BY-4.0",
        "inspected": 0,
        "copied_by_class": {},
        "corrupt": 0,
        "corrupt_samples": [],
        "duplicates_exact": 0,
        "skipped": {},
        "uncertain_mappings": [],
    }
    for img_path in sorted(akh_dir.iterdir()):
        if not img_path.is_file():
            continue
        if img_path.name in (".gitattributes", "README.md") or img_path.name.startswith("."):
            continue
        rel = img_path.relative_to(akh_dir).as_posix()
        _copy_if_valid(
            img_path,
            rel,
            "Full_Overflowing",
            "Akhila-9849/Garbage_Bin_overflow_images",
            "akhila",
            "overflowing_bin",
            "CC-BY-4.0",
            raw_dir,
            seen_sha256,
            manifest_rows,
            akh_stats,
        )
    report["sources"]["Akhila-9849/Garbage_Bin_overflow_images"] = akh_stats

    # 4. Inspect UniqueData/outdoor_garbage (CC-BY-ND-4.0, 100-image commercial preview)
    ud_dir = downloaded_paths["UniqueData/outdoor_garbage"]
    ud_extract_dir = ud_dir / "_extracted_preview"
    ud_tar = ud_dir / "data" / "images.tar.gz"
    if ud_tar.is_file() and not ud_extract_dir.exists():
        ud_extract_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(ud_tar, "r:gz") as tf:
            tf.extractall(ud_extract_dir, filter="data")

    ud_csv = ud_dir / "data" / "outdoor_garbage.csv"
    ud_stats = {
        "download_status": "downloaded",
        "license": "CC-BY-ND-4.0 (NoDerivatives; 100-image sample preview for commercial dataset)",
        "inspected": 0,
        "copied_by_class": {},
        "corrupt": 0,
        "corrupt_samples": [],
        "duplicates_exact": 0,
        "skipped": {},
        "uncertain_mappings": [],
    }
    if ud_csv.is_file():
        with open(ud_csv, "r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            ud_stats["inspected"] += 1
            ann = row.get("annotations", "")
            # Check file integrity in extracted archive for accurate reporting
            img_name = (row.get("image") or row.get("image_name") or "").strip()
            candidates = list(ud_extract_dir.rglob(img_name)) if img_name else []
            if candidates:
                ok, _, _, _, err = _validate_image(candidates[0])
                if not ok:
                    ud_stats["corrupt"] += 1
                    ud_stats["corrupt_samples"].append(f"{img_name}: {err}")
            ud_stats["skipped"]["excluded_cc_by_nd_license_and_ambiguous_tags"] = (
                ud_stats["skipped"].get("excluded_cc_by_nd_license_and_ambiguous_tags", 0) + 1
            )
    ud_stats["uncertain_mappings"].append(
        "All 100 sample images excluded from raw/ training folders: (1) CC-BY-ND-4.0 prohibits "
        "distributing derivative works (such as trained models); (2) 'is_empty' explicitly includes "
        "both empty and half-full bins; (3) 'is_scattered' represents waste outside the bin."
    )
    report["sources"]["UniqueData/outdoor_garbage"] = ud_stats

    # Compute final totals & near-duplicate dHash stats on copied files
    for row in manifest_rows:
        report["totals_copied"][row["target_class"]] += 1

    # Check near-duplicate dHash pairs (<= 4 bits) among copied files
    near_dup_count = 0
    hashes = [int(r["dhash"], 16) for r in manifest_rows]
    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            if (hashes[i] ^ hashes[j]).bit_count() <= 4:
                near_dup_count += 1
                break
    report["copied_near_duplicate_dhash_le4"] = near_dup_count

    manifest_path = raw_dir / "provenance_manifest.csv"
    with open(manifest_path, "w", encoding="utf-8", newline="") as f:
        fieldnames = [
            "copied_path",
            "target_class",
            "source_dataset",
            "original_relative_path",
            "original_label",
            "sha256",
            "dhash",
            "width",
            "height",
            "license",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(manifest_rows)

    report_path = raw_dir / "import_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
