# Community Waste Reporting and Collection Coordination System

A full-stack prototype where public residents report waste bins or collection needs with photos and GPS/map coordinates, administrators allocate geographic areas to sub-offices and review potential duplicate reports, sub-offices assign work to collectors, and collectors update field task status.

---

## Technology Stack

- **Frontend:** React 19, Vite, React Router, Leaflet + OpenStreetMap (`react-leaflet`)
- **Backend:** Python Flask REST API, SQLAlchemy, SQLite (prototype), PyJWT, Werkzeug password hashing, Pillow
- **Testing:** Pytest (backend integration & RBAC tests)

---

## Project Structure

```text
evsel/
├── README.md
├── docs/
│   └── PHASE10_ROADMAP.md
├── backend/
│   ├── .env.example
│   ├── pytest.ini
│   ├── requirements.txt
│   ├── run.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── auth.py
│   │   ├── config.py
│   │   ├── extensions.py
│   │   ├── models.py
│   │   ├── seed.py
│   │   ├── routes/
│   │   │   ├── public_routes.py
│   │   │   ├── auth_routes.py
│   │   │   ├── admin_routes.py
│   │   │   ├── suboffice_routes.py
│   │   │   └── collector_routes.py
│   │   ├── services/
│   │   │   ├── ai_service.py
│   │   │   ├── audit_service.py
│   │   │   ├── duplicate_service.py
│   │   │   ├── geo_service.py
│   │   │   ├── storage_service.py
│   │   │   └── task_service.py
│   │   └── utils/
│   │       └── validators.py
│   ├── tests/
│   └── uploads/
└── frontend/
    ├── .env.example
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── api/client.js
        ├── context/AuthContext.jsx
        ├── components/
        ├── pages/
        └── utils/
```

---

## Setup & Run Instructions (Windows PowerShell)

### Quick Start (`.bat`)
Double-click [start.bat](start.bat) or run `.\start.bat` from the project root to create missing `.env` files, ensure dependencies and initial sample database exist, and launch both servers in separate windows.

### 1. Backend Setup

```powershell
cd c:\Users\Adarshst\Desktop\evsel\backend
Copy-Item .env.example .env
# Edit .env to set strong SECRET_KEY and JWT_SECRET_KEY values

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Optional — seed clearly labeled **development sample** sub-offices, staff accounts, and sample areas:

```powershell
cd c:\Users\Adarshst\Desktop\evsel\backend
.\.venv\Scripts\python.exe -m app.seed
```

Start the Flask backend server:

```powershell
cd c:\Users\Adarshst\Desktop\evsel\backend
.\.venv\Scripts\python.exe run.py
```

The API runs on `http://127.0.0.1:5000`.

### 2. Frontend Setup

```powershell
cd c:\Users\Adarshst\Desktop\evsel\frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

### 3. Run Automated Tests & Production Build

```powershell
# Backend pytest suite
cd c:\Users\Adarshst\Desktop\evsel\backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend production build check
cd c:\Users\Adarshst\Desktop\evsel\frontend
npm run build
```

---

## Configuration (`backend/.env`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | dev fallback | Flask session/app secret (set strong value in `.env`) |
| `JWT_SECRET_KEY` | dev fallback | Signing key for JWT auth tokens |
| `JWT_EXPIRES_HOURS` | `24` | Access token lifetime in hours |
| `DATABASE_URL` | `sqlite:///evsel_waste.db` | SQLAlchemy database URI |
| `UPLOAD_FOLDER` | `uploads` | Local prototype directory for uploaded images |
| `MAX_UPLOAD_SIZE_MB` | `10` | Maximum image upload size in MB |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins |
| `DUPLICATE_DISTANCE_METERS` | `20` | Geographic distance threshold (meters) for flagging likely duplicates |
| `DUPLICATE_MIN_IMAGE_SIMILARITY` | `0.72` | Minimum dHash similarity (`0.0`–`1.0`) required to flag within distance |
| `DUPLICATE_EMBEDDING_SIMILARITY` | `0.90` | Minimum cosine similarity for cross-angle visual duplicate detection |
| `AI_PROVIDER_MODE` | `environmental` | `environmental` (trained + COCO + CLIP), `trained`, `unavailable`, `placeholder`, or `custom` |
| `AI_MODEL_DIR` | `models/waste_env_v1` | Path to saved trained model artifacts (`model.pt`, `class_mapping.json`, `preprocessing_config.json`) |
| `AI_MODEL_CLASS` | *(empty)* | Dotted import path to a `BaseWasteImageAnalyzer` subclass when `AI_PROVIDER_MODE=custom` |
| `ENABLE_COCO_DETECTOR` | `true` | Enable pretrained COCO SSDLite320 living-being & object detection |
| `ENABLE_CLIP_SCREENING` | `true` | Enable pretrained CLIP zero-shot hazard/smoke/location verification screening |

---

## User Roles & Workflow

1. **Public User (No Login Required)**
   - Opens `/` (**Home** — environmental overview without a map) and navigates to `/report` (**Reports** tab).
   - Captures a live camera photo or uploads a JPG/PNG/WEBP image; device GPS automatically populates read-only coordinates.
   - Pre-submission validation (`POST /api/public/reports/validate`) displays AI category, confidence, severity/priority, living-being exclusion, public/private location validation, and duplicate detection before final submission (`POST /api/public/reports`).
   - Tracks progress at `/track` or views public reports and filters (status, date, area, sub-office) at `/dashboard`. No private user contact data is exposed on public endpoints.
2. **Administrator (`/admin`)**
   - Creates and manages sub-offices, staff accounts (`sub_office`, `collector`, `admin`), and geographic areas (`circle` or GeoJSON `polygon`), allocating areas to sub-offices.
   - Reviews flagged `DuplicateCandidate` matches (`Confirm Duplicate` or `Dismiss`), updates report statuses, assigns tasks, configures priority thresholds (`/api/admin/priority-settings`), and audits changes via `AuditLog`.
3. **Sub-Office Manager (`/sub-office`)**
   - Restricted on the backend to only reports and areas belonging to their `sub_office_id`.
   - Views collector workload, assigns collection tasks to collectors in their sub-office, and reassigns tasks when needed.
4. **Collector (`/collector`)**
   - Restricted on the backend to only their own assigned tasks within their sub-office.
   - Opens OpenStreetMap / Google Maps navigation links, views report image/description/AI status, and updates task status (`Assigned`, `In Progress`, `Collected`, `Unable to Collect`) with optional completion notes and completion photos.

### Development Seed Accounts (`python -m app.seed`)
> **Development Only:** Change or remove these accounts before any non-local deployment.

- **Admin:** `admin@example.local` / `AdminPass!123`
- **North Sub-Office Manager:** `north.manager@example.local` / `ManagerPass!123`
- **South Sub-Office Manager:** `south.manager@example.local` / `ManagerPass!123`
- **North Collector:** `collector.north@example.local` / `CollectorPass!123`
- **South Collector:** `collector.south@example.local` / `t`

---

## AI Analysis, Training Pipeline & Duplicate Detection

- **Trained Environmental Classifier (`waste_env_v1.0.0`, `mobilenet_v3_small`):**
  - Trained on `waste_env_ds_v1` (`6,704` images across `4,229` `dHash`-clustered scenes from `garythung/trashnet` [MIT], `dmedhi/garbage-image-classification-detection` [CC-BY-4.0], `Akhila-9849/Garbage_Bin_overflow_images` [CC-BY-4.0], and `akirsch1/waste-bin-dataset` [CC-BY-SA-4.0]).
  - Held-out test evaluation (`1,009` images): **`92.17%` accuracy**, **`89.26%` macro F1**.
- **Pretrained Safety & Screening Stages:**
  - COCO `ssdlite320_mobilenet_v3_large` detects living people, animals, and indoor/outdoor objects.
  - `openai/clip-vit-base-patch32` screens experimental categories (suspected animal carcasses, chemical/oil/biomedical hazards, visible smoke/vapor, and private indoor rooms), always routing uncertain hazards/carcasses/locations to human verification rather than guessing or falsely claiming toxic gas detection.

### ML Training & Evaluation Commands (Windows PowerShell)

```powershell
cd c:\Users\Adarshst\Desktop\evsel\backend
.\.venv\Scripts\python.exe -m ml.prepare_env_dataset
.\.venv\Scripts\python.exe -m ml.train_env_model --epochs 6 --batch-size 32 --lr 0.0004
```
Artifacts and metrics are saved to `backend/models/waste_env_v1/` (`model.pt`, `class_mapping.json`, `preprocessing_config.json`, `training_config.json`, `evaluation_report.json`).

- **Duplicate Detection:** Incoming reports check normalized RGB `SHA-256`, `dHash` + spatial embedding similarity, and `DUPLICATE_DISTANCE_METERS` (`20` m) against unresolved reports. Exact and nearby duplicates block duplicate incident creation before final submission (allowing explicit override only for visually similar nearby matches, and allowing new reports near already-resolved incidents).

---

## Known Limitations

- **Experimental Zero-Shot Categories:** Dead-animal carcasses, chemical/oil/biomedical hazards, visible smoke/vapor, and private-vs-public room distinctions use pretrained COCO/CLIP screening rather than dedicated fine-tuned training splits and are flagged for human verification when uncertain. Cameras cannot detect invisible gases or odors.
- **Automatic GPS Over Plain HTTP LAN:** Modern mobile browsers block `navigator.geolocation` on non-`localhost` plain HTTP LAN origins; use `localhost` or local HTTPS (`mkcert` / Caddy) for automatic GPS on phones.
- **Prototype Storage & Database:** Uses SQLite and local filesystem storage (`backend/uploads/`) suitable for prototype/development use rather than multi-worker cloud production.
- **Video Uploads Deferred:** Video reporting is intentionally blocked until Phase 10 is implemented (see [docs/PHASE10_ROADMAP.md](docs/PHASE10_ROADMAP.md)).
