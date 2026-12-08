"""Generate visual contact sheets and dataset-readiness statistics without modifying raw/ or sources/."""

from collections import Counter
import csv
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat

from app.services.storage_service import compute_dhash
from ml.prepare_dataset import assign_leakage_safe_groups


def make_contact_sheet(
    items: list[tuple[Path, str]],
    out_path: Path,
    cols: int = 4,
    thumb_w: int = 340,
    thumb_h: int = 240,
    label_h: int = 44,
    title: str = "",
) -> None:
    if not items:
        return
    rows = (len(items) + cols - 1) // cols
    pad = 14
    title_h = 46 if title else 10
    sheet_w = pad + cols * (thumb_w + pad)
    sheet_h = title_h + rows * (thumb_h + label_h + pad) + pad

    canvas = Image.new("RGB", (sheet_w, sheet_h), (248, 250, 249))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    if title:
        draw.text((pad, 14), title, fill=(20, 40, 30), font=font)

    for idx, (img_path, label) in enumerate(items):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (thumb_w + pad)
        y0 = title_h + r * (thumb_h + label_h + pad)

        draw.rectangle(
            [x0 - 1, y0 - 1, x0 + thumb_w + 1, y0 + thumb_h + label_h + 1],
            outline=(205, 215, 210),
            fill=(255, 255, 255),
        )
        with Image.open(img_path) as im:
            fitted = ImageOps.contain(im.convert("RGB"), (thumb_w, thumb_h))
        paste_x = x0 + (thumb_w - fitted.width) // 2
        paste_y = y0 + (thumb_h - fitted.height) // 2
        canvas.paste(fitted, (paste_x, paste_y))

        # Wrap long filename cleanly across 2 lines inside label area
        line1 = label[:44]
        line2 = label[44:88] if len(label) > 44 else ""
        draw.text((x0 + 4, y0 + thumb_h + 4), line1, fill=(20, 30, 25), font=font)
        if line2:
            draw.text((x0 + 4, y0 + thumb_h + 20), line2, fill=(60, 75, 68), font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")


def main() -> None:
    backend_dir = Path(__file__).resolve().parent.parent
    raw_dir = backend_dir / "datasets" / "raw"
    sources_dir = backend_dir / "datasets" / "sources"
    review_dir = backend_dir / "datasets" / "review"
    review_dir.mkdir(parents=True, exist_ok=True)

    # 1. Contact sheet for all 33 real/halffull images
    halffull_dir = sources_dir / "akirsch1__waste-bin-dataset" / "real" / "halffull"
    halffull_files = sorted([p for p in halffull_dir.iterdir() if p.is_file()])
    halffull_items = [(p, f"#{i+1}: {p.name}") for i, p in enumerate(halffull_files)]
    make_contact_sheet(
        halffull_items,
        review_dir / "halffull_contact_sheet.png",
        cols=4,
        thumb_w=340,
        thumb_h=240,
        label_h=44,
        title=f"akirsch1/waste-bin-dataset - real/halffull ({len(halffull_files)} images) - Review Only",
    )

    # 2. Load provenance_manifest.csv (without modifying it)
    with open(raw_dir / "provenance_manifest.csv", "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    not_full_rows = [r for r in rows if r["target_class"] == "Not_Full"]
    full_ak_rows = [
        r
        for r in rows
        if r["target_class"] == "Full_Overflowing"
        and r["source_dataset"] == "akirsch1/waste-bin-dataset"
    ]
    full_akh_rows = [
        r
        for r in rows
        if r["target_class"] == "Full_Overflowing"
        and r["source_dataset"] == "Akhila-9849/Garbage_Bin_overflow_images"
    ]

    # Sample 12 Not_Full thumbnails evenly
    nf_step = max(1, len(not_full_rows) // 12)
    nf_sample = not_full_rows[::nf_step][:12]
    make_contact_sheet(
        [(raw_dir / r["copied_path"], f"akirsch1: {Path(r['original_relative_path']).name}") for r in nf_sample],
        review_dir / "not_full_samples.png",
        cols=4,
        thumb_w=300,
        thumb_h=210,
        label_h=38,
        title=f"Not_Full Representative Samples ({len(nf_sample)} of {len(not_full_rows)})",
    )

    # Sample 4 from akirsch1 real/full + 8 evenly across Akhila-9849
    ak_step = max(1, len(full_ak_rows) // 4)
    akh_step = max(1, len(full_akh_rows) // 8)
    full_sample = full_ak_rows[::ak_step][:4] + full_akh_rows[::akh_step][:8]
    make_contact_sheet(
        [
            (
                raw_dir / r["copied_path"],
                f"{'akirsch1' if 'akirsch1' in r['source_dataset'] else 'Akhila'}: {Path(r['original_relative_path']).name}",
            )
            for r in full_sample
        ],
        review_dir / "full_overflowing_samples.png",
        cols=4,
        thumb_w=300,
        thumb_h=210,
        label_h=38,
        title=f"Full_Overflowing Representative Samples (4 akirsch1 + 8 Akhila-9849 of {len(full_ak_rows) + len(full_akh_rows)})",
    )

    # 3. Compute exact dHash near-duplicate cluster counts & resolution/brightness stats
    records_for_grouping = [
        {
            "filepath": (raw_dir / r["copied_path"]).as_posix(),
            "label": r["target_class"],
            "dhash": r["dhash"],
            "source": r["source_dataset"],
            "width": int(r["width"]),
            "height": int(r["height"]),
        }
        for r in rows
    ]
    grouped_d6 = assign_leakage_safe_groups([dict(x) for x in records_for_grouping], max_dhash_distance=6)
    grouped_d4 = assign_leakage_safe_groups([dict(x) for x in records_for_grouping], max_dhash_distance=4)

    stats = {
        "halffull_count": len(halffull_files),
        "class_counts": dict(Counter(r["target_class"] for r in rows)),
        "source_breakdown": dict(
            Counter((r["target_class"], r["source_dataset"]) for r in rows)
        ),
        "unique_groups_dhash_le6": {
            cls: len({r["group_id"] for r in grouped_d6 if r["label"] == cls})
            for cls in ("Not_Full", "Almost_Full", "Full_Overflowing", "Unable_to_Assess")
        },
        "unique_groups_dhash_le4": {
            cls: len({r["group_id"] for r in grouped_d4 if r["label"] == cls})
            for cls in ("Not_Full", "Almost_Full", "Full_Overflowing", "Unable_to_Assess")
        },
        "resolution_by_source": {},
    }

    for src in ("akirsch1/waste-bin-dataset", "Akhila-9849/Garbage_Bin_overflow_images"):
        sub = [r for r in records_for_grouping if r["source"] == src]
        widths = [r["width"] for r in sub]
        heights = [r["height"] for r in sub]
        # Brightness stats on up to 100 evenly spaced samples
        step = max(1, len(sub) // 100)
        lumas = []
        for r in sub[::step][:100]:
            with Image.open(r["filepath"]) as im:
                lumas.append(ImageStat.Stat(im.convert("L")).mean[0])
        stats["resolution_by_source"][src] = {
            "count": len(sub),
            "width_min_max": [min(widths), max(widths)],
            "height_min_max": [min(heights), max(heights)],
            "mean_brightness_avg": round(sum(lumas) / len(lumas), 1),
        }

    # Convert tuple keys for JSON serialization
    stats["source_breakdown"] = {f"{k[0]} | {k[1]}": v for k, v in stats["source_breakdown"].items()}
    with open(review_dir / "readiness_stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)

    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
