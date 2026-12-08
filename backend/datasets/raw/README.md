# Bin-Fill Dataset Directory (`backend/datasets/raw/`)

Place labeled bin-fill images here before running `python -m ml.prepare_dataset`.

## Required Classes

Only images with **real bin-fill condition labels** are valid. Do **not** convert unrelated waste-material labels (such as `plastic`, `paper`, `metal`, `glass`) into bin-fill labels.

Use either **Option A (Class Subfolders)** or **Option B (`labels.csv` Manifest)**:

### Option A: Subfolder Layout
```text
backend/datasets/raw/
├── Not_Full/           # Label: "Not Full" (empty or partially filled bin with room left)
├── Almost_Full/        # Label: "Almost Full" (bin near capacity, ~75-95% full visually)
├── Full_Overflowing/   # Label: "Full/Overflowing" (completely full or spilling over)
├── Unable_to_Assess/   # Label: "Unable to Assess" (blurry, dark, occluded, or no bin visible)
├── README.md
└── LICENSE.txt         # Include source & license details for your dataset
```

### Option B: `labels.csv` Manifest
Place `labels.csv` inside `backend/datasets/raw/` with columns:
```csv
filepath,label,scene_id
images/img001.jpg,Not Full,bin_park_01
images/img002.jpg,Full/Overflowing,bin_market_04
```
- `filepath`: relative path inside `backend/datasets/raw/`
- `label`: one of `Not Full`, `Almost Full`, `Full/Overflowing`, `Unable to Assess`
- `scene_id` *(optional)*: identifier grouping burst/same-location photos so they stay in the same train/val/test split

## Supported Image Formats
- `.jpg`, `.jpeg`, `.png`, `.webp` (minimum recommended resolution: 224×224 px)

## Recommended Dataset Size
- Minimum enforced by `prepare_dataset.py` default: **10+ distinct images per class** (recommended **100+ per class** across varied lighting, bin types, and locations for reliable generalization).
