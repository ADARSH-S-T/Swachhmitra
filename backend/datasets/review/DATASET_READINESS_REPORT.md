# Dataset Readiness & `real/halffull` Review Report

See visual contact sheets in this folder:
- `halffull_contact_sheet.png`
- `not_full_samples.png`
- `full_overflowing_samples.png`
- `readiness_stats.json`

## Current Class Counts & Unique Near-Duplicate Clusters
- `Not_Full`: **22** images (`22` clusters at `dHash <= 6`; source: `akirsch1/waste-bin-dataset` `real/empty`)
- `Almost_Full`: **0** images (`0` clusters)
- `Full_Overflowing`: **1,993** images (`1,777` clusters at `dHash <= 6`, `1,847` at `dHash <= 4`; sources: `19` `akirsch1` `real/full` + `1,974` `Akhila-9849`)
- `Unable_to_Assess`: **0** images (`0` clusters)

## Key Shortcut Risks Observed
1. **Camera Angle Shortcut:** 100% of `Not_Full` (22/22) are strictly top-down shots of small indoor/patio household buckets (`720x720` PNG), whereas 99% of `Full_Overflowing` (1,974/1,993) are street-level/truck-cam outdoor scenes (`640x640` JPEG).
2. **Label Noise in `Akhila-9849`:** Spot-check of 8 `Akhila-9849` samples revealed closed-lid dumpsters (`Garbage_Bin_overflow_01723.jpg`), damaged empty bins (`01477.jpg`), nearly empty yellow wheelie bins (`00985.jpg`), watermarks (`00247.jpg`), and truck hopper-cam OSD frames (`00493.jpg`, `00739.jpg`).
3. **Recommended Balanced Minimum Target:** At least **100+ cleaned unique scenes per class** (300–500+ for production) of **street-level phone-camera photos of outdoor/public bins** across all four classes (`Not_Full`, `Almost_Full`, `Full_Overflowing`, `Unable_to_Assess`), downsampling/cleaning `Akhila-9849` rather than training 22 vs 1,993.
