# Flask Backend Architecture & API Documentation

This document describes the Flask REST API in `backend/app/`, including application factory setup, configuration, authentication & RBAC, database models, services, security controls, and every API endpoint.

---

## 1. Application Structure (`backend/`)

```text
backend/
├── run.py                          # Development entrypoint (Flask dev server)
├── .env / .env.example             # Environment configuration
├── requirements.txt                # Python dependencies
├── pytest.ini                      # Pytest configuration
├── app/
│   ├── __init__.py                 # create_app() factory, CORS, security headers, SQLite migrations, /api/health
│   ├── config.py                   # Config, DevelopmentConfig, ProductionConfig, TestConfig
│   ├── extensions.py               # SQLAlchemy db instance
│   ├── auth.py                     # JWT creation/verification & @require_auth decorator
│   ├── models.py                   # SQLAlchemy models + UTCDateTime / format_utc_iso helpers
│   ├── seed.py                     # Development sample seed data (python -m app.seed)
│   ├── routes/
│   │   ├── auth_routes.py          # /api/auth/*
│   │   ├── public_routes.py        # /api/public/*
│   │   ├── citizen_routes.py       # /api/citizen/*
│   │   ├── collector_routes.py     # /api/collector/*
│   │   ├── suboffice_routes.py     # /api/suboffice/*
│   │   ├── admin_routes.py         # /api/admin/*
│   │   └── media_routes.py         # /api/media/*
│   ├── services/
│   │   ├── ai_service.py           # Citizen waste-report AI analyzer orchestration
│   │   ├── vision_pipeline.py      # waste_env_v1 + COCO + CLIP multi-stage pipeline
│   │   ├── empty_bin_service.py    # Separate collector Empty-Bin Verifier & rollout gate
│   │   ├── duplicate_service.py    # SHA-256, dHash, visual embedding & 20m duplicate screening
│   │   ├── geo_service.py          # Coordinate validation, Haversine, circle & GeoJSON polygon matching
│   │   ├── priority_service.py     # Priority/severity rules & SystemSetting thresholds
│   │   ├── storage_service.py      # Image verification, EXIF normalization, safe UUID storage
│   │   ├── task_service.py         # Collection task assignment, photo verification, retries, manual review
│   │   └── audit_service.py        # Immutable AuditLog recording
│   └── utils/
│       ├── validators.py           # error_response, parse_positive_int, parse_optional_client_timestamp
│       └── rate_limiter.py         # Thread-safe sliding-window per-IP rate limiter
└── tests/                          # Pytest integration, ML, RBAC, timestamp, GPS & security suites
```

---

## 2. Application Factory & Startup (`app/__init__.py`)

`create_app(config_class=None)` initializes the Flask application:

1. **Configuration Selection:** Uses `get_config()` based on `FLASK_ENV`:
   - `development` → `DevelopmentConfig`
   - `testing` → `TestConfig`
   - `production` (default) → `ProductionConfig`
2. **Production Secret Guard:** When `FLASK_ENV=production` (and not `TESTING` / `DEBUG` / `ALLOW_INSECURE_DEFAULTS`), startup raises `RuntimeError` if `SECRET_KEY` or `JWT_SECRET_KEY` uses default placeholders or is shorter than 16 characters.
3. **Storage & Database Initialization:**
   - Creates `UPLOAD_FOLDER` and SQLite parent directory (`backend/instance/`).
   - Calls `db.create_all()` and runs `_run_sqlite_column_migrations(db)` to safely add new columns via `ALTER TABLE` on existing SQLite databases.
4. **CORS:** Configured for `/api/*` using `CORS_ORIGINS` (plus private RFC 1918 LAN IP regex when `FLASK_ENV=development` and `ALLOW_LAN_CORS=true`).
5. **Security Response Headers (`@app.after_request`):**
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - `Referrer-Policy: strict-origin-when-cross-origin`
   - `Permissions-Policy: camera=(self), geolocation=(self)`
   - `Cache-Control: no-store` on `/api/auth/*` responses.
6. **Global Error Handlers:** Returns consistent JSON `{"error": "..."}` for `404`, `413` (`RequestEntityTooLarge`), and `500`.

---

## 3. Configuration (`app/config.py`)

| Variable | Default | Description |
| --- | --- | --- |
| `FLASK_ENV` | `production` | `development`, `testing`, or `production` |
| `FLASK_DEBUG` | `false` | Debug flag (only applied in `DevelopmentConfig`) |
| `SECRET_KEY` | dev fallback | Flask secret key (must be ≥16 chars and non-default in production) |
| `JWT_SECRET_KEY` | dev fallback | HS256 JWT signing key (must be ≥16 chars and non-default in production) |
| `JWT_EXPIRES_HOURS` | `24` | Access token lifetime in hours |
| `DATABASE_URL` | `sqlite:///evsel_waste.db` | SQLAlchemy URI (relative SQLite paths resolve under `backend/instance/`) |
| `UPLOAD_FOLDER` | `uploads` | Root directory for report and completion images |
| `MAX_UPLOAD_SIZE_MB` | `10` | Max upload size in MB (`MAX_CONTENT_LENGTH`) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed origins |
| `ALLOW_LAN_CORS` | `true` | Enables RFC 1918 LAN origin matching in `DevelopmentConfig` |
| `RATE_LIMIT_ENABLED` | `true` (`false` in `TestConfig`) | Enables sliding-window per-IP rate limiting |
| `ALLOW_INSECURE_DEFAULTS` | `false` (`true` in dev/test) | Override for non-production secret check |
| `DUPLICATE_DISTANCE_METERS` | `20` | Geographic radius (meters) for duplicate matching |
| `DUPLICATE_MIN_IMAGE_SIMILARITY` | `0.72` | Minimum dHash similarity (`0.0–1.0`) |
| `DUPLICATE_EMBEDDING_SIMILARITY` | `0.90` (`.env`: `0.84`) | Minimum cosine similarity for visual embeddings |
| `AI_PROVIDER_MODE` | `environmental` | Citizen classifier mode: `environmental`, `trained`, `unavailable`, `placeholder`, `custom` |
| `AI_MODEL_DIR` | `models/waste_env_v1` | Citizen waste-classification model directory |
| `ENABLE_COCO_DETECTOR` | `true` | Enable COCO SSDLite320 living-being & indoor/outdoor object screening |
| `ENABLE_CLIP_SCREENING` | `true` | Enable CLIP zero-shot hazard/location/carcass screening |
| `EMPTY_BIN_VERIFIER_MODE` | `manual_review` | Collector verifier mode: `manual_review`, `trained`, `unavailable`, `custom` |
| `EMPTY_BIN_MODEL_DIR` | `models/empty_bin_v1` | Separate collector empty-bin model directory |
| `EMPTY_BIN_CONFIDENCE_THRESHOLD` | `0.85` | Fallback acceptance threshold when model config is absent |
| `EMPTY_BIN_AUTO_COMPLETE_ENABLED` | `false` | Enables auto-completion only if `mode=trained` and `evaluation_report.json` has `is_validated=true` |
| `EMPTY_BIN_TIMEOUT_SECONDS` | `20` | Inference timeout before safe fallback to manual review |

---

## 4. Authentication & RBAC (`app/auth.py`)

- **Tokens:** HS256 JWT tokens signed with `JWT_SECRET_KEY`, carrying `sub` (user ID), `role`, `sub_office_id`, `iat`, `exp`.
- **Roles (`User.VALID_ROLES`):** `admin`, `sub_office` (Local Authority), `collector` (Staff), `citizen`.
- **Decorator (`@require_auth(*allowed_roles)`):**
  - Reads `Authorization: Bearer <token>` (media endpoints also accept `?token=<jwt>` for `<img>` tags via `authenticate_request_user(allow_query_token=True)`).
  - Verifies user exists and `is_active=True` (`401` otherwise).
  - Rejects users without a valid role in `User.VALID_ROLES` with `403` (`"Your account has no assigned role. Please contact an administrator."`).
  - Checks `allowed_roles` (`403` if unauthorized) and attaches `g.current_user`.
- **Scoping Rules Enforced Server-Side:**
  - `citizen`: Can access only reports where `citizen_id == current_user.id`.
  - `collector`: Can view and update only tasks where `collector_id == current_user.id` and matching `sub_office_id`.
  - `sub_office`: Scoped strictly to its active `sub_office_id` (reports, areas, staff creation/management, task assignment/reassignment, and manual review).
  - `admin`: System-wide access; creating/modifying `admin` accounts or `is_super_admin` requires `current_user.is_super_admin=True`.

---

## 5. Database Models & UTC Timestamps (`app/models.py`)

All timestamp columns use `UTCDateTime` (a SQLAlchemy `TypeDecorator` that normalizes incoming datetimes to UTC on bind and re-attaches `timezone.utc` when reading from SQLite) and serialize via `format_utc_iso(...)` with an explicit `Z` suffix (`YYYY-MM-DDTHH:MM:SS.ffffffZ`).

| Model | Table | Key Columns & Purpose |
| --- | --- | --- |
| `SubOffice` | `sub_offices` | Local Authority office (`name`, `code`, contact info, `is_active`) |
| `User` | `users` | Accounts across all 4 roles (`email`, `password_hash`, `role`, `is_super_admin`, `sub_office_id`, `created_by_id`, `is_active`) |
| `Area` | `areas` | Service boundaries (`circle` with `center_lat`/`center_lng`/`radius_meters`, or GeoJSON `polygon`) allocated to a `SubOffice` |
| `WasteReport` | `waste_reports` | Citizen reports (`public_id` `WR-XXXXXXXX`, `citizen_id`, `image_path`, `image_sha256`, `image_phash`, `image_embedding`, `latitude`, `longitude`, `location_source`, `gps_accuracy_meters`, `manual_address`, `status`, `review_state`, `priority`, `duplicate_status`, `ai_*` fields, `ai_analyzed_at`, `client_captured_at`, `created_at`, `updated_at`, `completed_at`) |
| `DuplicateCandidate` | `duplicate_candidates` | Near-duplicate pairs (`report_id`, `candidate_report_id`, `distance_meters`, `image_similarity`, `review_status`, `reviewed_by_id`, `reviewed_at`) |
| `CollectionTask` | `collection_tasks` | Field tasks (`report_id`, `collector_id`, `assigned_by_id`, `sub_office_id`, `status`, `attempt_count`, `total_attempts`, `return_count`, `last_ai_*`, `reviewed_by_id`, `reviewed_at`, `review_decision`, `review_reason`, `assigned_at`, `started_at`, `collected_at`, `completed_at`) |
| `TaskPhotoAttempt` | `task_photo_attempts` | Per-upload clean-bin history (`task_id`, `attempt_number`, `cycle_number`, `photo_path`, `image_sha256`, `notes`, `ai_status`, `ai_predicted_class`, `ai_outcome`, `ai_confidence`, `ai_threshold`, `ai_model_name`, `ai_model_version`, `ai_is_validated`, `ai_explanation`, `resulting_task_status`, `client_captured_at`, `ai_analyzed_at`, `created_at`) |
| `TaskStatusHistory` | `task_status_history` | Unified public-safe + internal timeline entries (`event_type`, `from_status`, `to_status`, `public_summary`, `internal_note`, `created_at`) |
| `AuditLog` | `audit_logs` | Immutable action trail (`user_id`, `action`, `entity_type`, `entity_id`, `details` JSON, `created_at`) |
| `SystemSetting` | `system_settings` | Persisted runtime settings (e.g. `priority_thresholds`) |

---

## 6. REST API Endpoints

### Health (`app/__init__.py`)
- `GET /api/health` — Public health check returning `status`, `ai_provider_mode`, `empty_bin_verifier_mode`, `empty_bin_auto_complete_enabled`, and `duplicate_distance_meters`.

### Authentication (`/api/auth` — `auth_routes.py`)
- `POST /api/auth/login` *(Rate limit: 20/min per IP)* — Common login for all roles (`email`, `password`). Returns `{"token", "user"}` or `401`/`403`.
- `POST /api/auth/register` *(Rate limit: 10/min per IP)* — Public self-registration strictly restricted to `citizen` (`403` if `role`, `sub_office_id`, or `is_super_admin` is supplied; password min 8 chars).
- `GET /api/auth/me` *(Auth required)* — Returns `{"user"}`.

### Public Reporting & Map (`/api/public` — `public_routes.py`)
- `GET /api/public/filters` — Returns valid `statuses`, `priorities`, `areas`, and public-safe `sub_offices` (`id`, `name`, `code`; omits contact PII).
- `GET /api/public/reports` — Lists public-safe reports. Supports query filters: `status`, `area_id`, `sub_office_id`, `date_from`, `date_to`, `tz_offset_minutes` (`-840..840`), `search`.
- `POST /api/public/reports/validate` *(Rate limit: 40/min per IP)* — Multipart pre-submission validation (`photo`, `latitude`, `longitude`, optional `location_source`, `gps_accuracy_meters`, `manual_address`). Runs image checks, citizen AI screening, service-area matching, and duplicate evaluation without saving permanent media.
- `POST /api/public/reports` *(Rate limit: 20/min per IP)* — Submits a waste report (associates `citizen_id` if a valid citizen Bearer token is sent). Enforces AI rejections (`422`), duplicate blocking (`409`, overridable only for `nearby_duplicate` when `confirm_different_issue=true`), and assigns unique `public_id` (`WR-...`).
- `GET /api/public/reports/<public_id>` — Looks up report status, public timeline, and `completion_photo_url` (only populated when viewer is authenticated and authorized for that report).
- `GET /api/public/media/<path:rel_path>` — Serves `reports/...` images safely; blocks `completions/...` (`403`) and path traversal (`404`).

### Citizen Portal (`/api/citizen` — `citizen_routes.py`, `@require_auth("citizen")`)
- `POST /api/citizen/reports` *(Rate limit: 25/min per IP)* — Submits a report owned by the authenticated citizen.
- `GET /api/citizen/reports` — Lists only the authenticated citizen's reports (up to 300) with timelines and completion photo URLs.
- `GET /api/citizen/reports/<public_id>` — Fetches single report owned by the citizen (`403` if owned by another user).
- `GET /api/citizen/contributions` — Returns `summary` (`accepted_reports`, `verified_reports`, `completed_reports`, `excluded_reports`, `in_progress_reports`), `current_month` goal & encouragement, and `monthly_history` (supports `tz_offset_minutes`), excluding `rejected` and `duplicate_confirmed` reports.

### Collector / Field Staff (`/api/collector` — `collector_routes.py`, `@require_auth("collector")`)
- `GET /api/collector/tasks` — Lists tasks assigned to the authenticated collector (optional `status` filter).
- `GET /api/collector/tasks/<int:task_id>` — Returns full task details (`403` if unassigned or different authority).
- `POST /api/collector/tasks/<int:task_id>/collect` — Multipart upload (`photo` required, optional `completion_note`, `client_captured_at`). Saves photo attempt, runs the separate Empty-Bin Verifier, and applies workflow rules:
  - `Empty` >= validated threshold (when validated & enabled) → `Completed`
  - `Not Empty` on Attempt 1 → `Retry Required` (allows 1 retry; rejects identical byte re-upload)
  - `Unclear`, `below_threshold`, unavailable/failed/unvalidated verifier, or Attempt 2 unsuccessful → `Awaiting Local Authority Review`
  - Post-return resubmission → `Awaiting Local Authority Review`
- `PATCH /api/collector/tasks/<int:task_id>/status` — Allows `In Progress` or `Collected` (with photo); blocks direct `Completed` (`403`).

### Local Authority (`/api/suboffice` — `suboffice_routes.py`, `@require_auth("sub_office")`)
- `GET /api/suboffice/overview` — Scoped summary, `areas`, `reports` (including unassigned reports in allocated areas), `collectors` workload, `staff`, `tasks`, `critical_alerts`, `awaiting_review_tasks`, and `completed_tasks`.
- `GET /api/suboffice/staff` — Lists `collector` staff under this Local Authority.
- `POST /api/suboffice/staff` — Creates a `collector` account strictly under this Local Authority (`403` for other roles or other authorities).
- `PATCH /api/suboffice/staff/<int:staff_id>` — Updates/activates/deactivates staff strictly within this Local Authority.
- `POST /api/suboffice/tasks` — Assigns a collection task (`report_id`, `collector_id`, optional `assignment_notes`) within scope (`409` if an active task already exists).
- `PATCH /api/suboffice/tasks/<int:task_id>/reassign` — Reassigns a non-completed/non-review task to another active collector in the same authority.
- `GET /api/suboffice/tasks/<int:task_id>` — Fetches task details scoped to this authority.
- `POST /api/suboffice/tasks/<int:task_id>/review` — Manual review on `Awaiting Local Authority Review` tasks (`decision`: `approve` or `return`; `reason` required when returning).

### Admin (`/api/admin` — `admin_routes.py`, `@require_auth("admin")`)
- `GET /api/admin/sub-offices`, `POST /api/admin/sub-offices`, `PATCH /api/admin/sub-offices/<int:office_id>`
- `GET /api/admin/users`, `POST /api/admin/users`, `PATCH /api/admin/users/<int:user_id>` *(creating/modifying `admin` or `is_super_admin` requires `is_super_admin=True`)*
- `GET /api/admin/areas`, `POST /api/admin/areas`, `PATCH /api/admin/areas/<int:area_id>` *(allocating an area to a sub-office also routes unassigned reports in that area)*
- `GET /api/admin/reports`, `PATCH /api/admin/reports/<int:report_id>` *(blocks direct `collected`/`completed` status bypass)*
- `POST /api/admin/reports/<int:report_id>/assign-task`, `POST /api/admin/reports/<int:report_id>/reanalyze`
- `GET /api/admin/tasks/<int:task_id>`, `POST /api/admin/tasks/<int:task_id>/review`
- `GET /api/admin/duplicates`, `POST /api/admin/duplicates/<int:candidate_id>/review`
- `GET /api/admin/priority-settings`, `PUT /api/admin/priority-settings`
- `GET /api/admin/analytics`, `GET /api/admin/empty-bin-verifier`
- `GET /api/admin/audit-logs`

### Protected Media (`/api/media` — `media_routes.py`)
- `GET /api/media/<path:rel_path>` — Requires JWT (`Authorization: Bearer` or `?token=`). For `completions/...` photos, grants access only to `admin`, the scoped `sub_office`, the assigned `collector`, or the owning `citizen`.

---

## 7. Running & Testing Commands (Windows PowerShell)

```powershell
# Run Flask development server
cd c:\Users\Adarshst\Desktop\evsel\backend
.\.venv\Scripts\python.exe run.py

# Seed sample development data (dev only)
.\.venv\Scripts\python.exe -m app.seed

# Run automated backend test suite
.\.venv\Scripts\python.exe -m pytest -v
```
