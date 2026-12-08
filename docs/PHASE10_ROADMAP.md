# Phase 10 Plan: Video Support & Real Computer Vision Model Integration

> **Current Status:** Planned only. Video uploads and real ML model inference are **not** active in the current prototype.

---

## 1. Video Upload & Processing Plan

1. **Upload Validation & Storage**
   - Allow `.mp4` and `.webm` (`video/mp4`, `video/webm`) with a dedicated size/duration cap (e.g., `MAX_VIDEO_SIZE_MB=50`, max 15–30 seconds).
   - Inspect container headers (e.g., via `ffprobe`) before persisting to prevent spoofed MIME types.
   - Store videos under `uploads/reports_video/YYYYMM/<uuid>.<ext>` using the existing path-traversal-safe storage service.

2. **Asynchronous Frame Extraction & Processing**
   - Extract representative keyframes (e.g., 1 frame per second or 3–5 evenly spaced frames) using `ffmpeg` in a background worker queue (e.g., RQ or Celery, or a lightweight thread/task queue for local prototype).
   - Save report immediately with `ai_status="pending"` and update `WasteReport` once frame analysis finishes (`completed` or `failed`).
   - Compute `dHash` on the clearest keyframe for spatial + visual duplicate matching.

3. **Frontend Updates**
   - Enable video selection in `PublicReportPage.jsx` with a `<video>` preview player and duration check.
   - Render `<video controls>` in `PublicTrackPage`, `DashboardPage`, `AdminPage`, and `CollectorPage` when `media_type === "video"`.

---

## 2. Real Computer Vision Model Training & Integration Plan

1. **Target Labels & Dataset Collection**
   - **Fill-Level Classes:** `empty`, `partially_full`, `full`, `overflowing`.
   - **Waste Categories:** `mixed_municipal`, `recyclable`, `organic`, `construction_debris`, `litter_pile`.
   - Collect labeled field photos from the community reporting system (with admin verification) and public waste datasets, ensuring balanced lighting, angles, and bin types.

2. **Model Architecture & Evaluation**
   - Fine-tune a lightweight vision backbone (e.g., MobileNetV3, EfficientNet-B0, or YOLOv8-cls/det) suitable for CPU or modest GPU inference.
   - Track macro-F1, per-class precision/recall, and calibration on a held-out test set before enabling in production.

3. **Plugging into `backend/app/services/ai_service.py`**
   - Implement a subclass of `BaseWasteImageAnalyzer` (for example `LocalONNXWasteAnalyzer` or `PyTorchWasteAnalyzer`):
     - Load weights once at initialization (e.g., ONNX Runtime or PyTorch `eval()`).
     - Return `AIAnalysisResult(status="completed", is_placeholder=False, model_name="...", fill_level="...", category="...", summary="...")`.
     - If confidence is below a calibrated threshold, report `"Uncertain — manual review recommended"` rather than guessing.
   - Set `AI_PROVIDER_MODE=custom` and `AI_MODEL_CLASS=app.services.custom_model.LocalONNXWasteAnalyzer` in `backend/.env`.
