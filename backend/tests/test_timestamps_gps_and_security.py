from datetime import datetime, timezone
import io
import sqlite3
import pytest

from app import create_app
from app.config import ProductionConfig, TestConfig
from app.extensions import db
from app.models import CollectionTask, WasteReport
from app.seed import seed_development_data
from app.utils.rate_limiter import reset_rate_limiter
from conftest import auth_headers, make_png_bytes


def test_sqlite_utc_timestamps_preserve_z_suffix_and_never_overwrite_created_at(tmp_path):
    db_file = (tmp_path / "tz_test.db").as_posix()

    class FileSqliteConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_file}"
        UPLOAD_FOLDER = str(tmp_path / "uploads")
        AI_PROVIDER_MODE = "placeholder"

    app = create_app(FileSqliteConfig)
    with app.app_context():
        seed_development_data()
        client = app.test_client()
        north_hdrs = auth_headers(client, "north.manager@example.local", "ManagerPass!123")
        col_hdrs = auth_headers(client, "collector.north@example.local", "CollectorPass!123")

        # Client sends a deliberately skewed non-authoritative clock (year 2020)
        res = client.post(
            "/api/public/reports",
            data={
                "photo": (make_png_bytes((15, 110, 45)), "ts.png", "image/png"),
                "latitude": "12.9716",
                "longitude": "77.5946",
                "client_captured_at": "2020-01-01T00:00:00Z",
            },
            content_type="multipart/form-data",
        )
        assert res.status_code == 201
        report = res.get_json()["report"]
        orig_created_at = report["created_at"]
        assert orig_created_at.endswith("Z")
        assert not orig_created_at.startswith("2020-")
        assert report["client_captured_at"] == "2020-01-01T00:00:00Z"
        assert report["ai_analysis"]["analyzed_at"].endswith("Z")

        # Assign, start, collect, verify -> original created_at must remain identical
        col_id = client.get("/api/suboffice/overview", headers=north_hdrs).get_json()["collectors"][0]["id"]
        task = client.post(
            "/api/suboffice/tasks",
            json={"report_id": report["id"], "collector_id": col_id},
            headers=north_hdrs,
        ).get_json()["task"]
        assert task["assigned_at"].endswith("Z")

        started = client.patch(
            f"/api/collector/tasks/{task['id']}/status",
            json={"status": "In Progress"},
            headers=col_hdrs,
        ).get_json()["task"]
        assert started["started_at"].endswith("Z")

        collected = client.post(
            f"/api/collector/tasks/{task['id']}/collect",
            data={
                "photo": (make_png_bytes((220, 220, 220)), "clean.png", "image/png"),
                "client_captured_at": "2021-05-05T10:00:00Z",
            },
            content_type="multipart/form-data",
            headers=col_hdrs,
        ).get_json()["task"]

        assert collected["status"] == "Awaiting Local Authority Review"
        assert collected["collected_at"].endswith("Z")
        assert collected["photo_attempts"][0]["created_at"].endswith("Z")
        assert collected["photo_attempts"][0]["client_captured_at"] == "2021-05-05T10:00:00Z"

        approved = client.post(
            f"/api/suboffice/tasks/{task['id']}/review",
            json={"decision": "approve", "reason": "Verified clean site photo."},
            headers=north_hdrs,
        ).get_json()["task"]
        assert approved["status"] == "Completed"
        assert approved["reviewed_at"].endswith("Z")
        assert approved["completed_at"].endswith("Z")

        # Verify report created_at was never overwritten by subsequent status transitions
        tracked = client.get(f"/api/public/reports/{report['public_id']}").get_json()["report"]
        assert tracked["created_at"] == orig_created_at
        assert tracked["completed_at"].endswith("Z")

        db.session.remove()
        db.drop_all()


def test_timezone_date_boundary_filtering_and_citizen_monthly_buckets(client):
    cit_hdrs = auth_headers(client, "citizen@example.local", "CitizenPass!123")
    res = client.post(
        "/api/citizen/reports",
        data={
            "photo": (make_png_bytes((50, 90, 140)), "boundary.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
            "description": "Midnight boundary test",
        },
        content_type="multipart/form-data",
        headers=cit_hdrs,
    )
    assert res.status_code == 201
    rep_id = res.get_json()["report"]["id"]

    # Set UTC timestamp to 2026-11-30T20:00:00Z:
    # - In UTC: Nov 30 (2026-11)
    # - In UTC+05:30 (tz_offset_minutes=-330): Dec 1 01:30 AM (2026-12)
    rep = db.session.get(WasteReport, rep_id)
    rep.created_at = datetime(2026, 11, 30, 20, 0, 0, tzinfo=timezone.utc)
    db.session.commit()

    # UTC date filter for 2026-12-01 should NOT match; UTC+05:30 filter for 2026-12-01 SHOULD match
    utc_dec1 = client.get("/api/public/reports?date_from=2026-12-01&date_to=2026-12-01").get_json()
    assert utc_dec1["count"] == 0

    ist_dec1 = client.get(
        "/api/public/reports?date_from=2026-12-01&date_to=2026-12-01&tz_offset_minutes=-330"
    ).get_json()
    assert ist_dec1["count"] == 1

    # Citizen monthly buckets shift cleanly by viewer timezone
    utc_contrib = client.get("/api/citizen/contributions?tz_offset_minutes=0", headers=cit_hdrs).get_json()
    assert utc_contrib["monthly_history"][0]["month"] == "2026-11"

    ist_contrib = client.get("/api/citizen/contributions?tz_offset_minutes=-330", headers=cit_hdrs).get_json()
    assert ist_contrib["monthly_history"][0]["month"] == "2026-12"


def test_gps_metadata_and_manual_location_fallback_persistence(client):
    # 1. GPS location with accuracy persisted and echoed back accurately
    r_gps = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((20, 130, 70)), "gps.png", "image/png"),
            "latitude": "12.971612",
            "longitude": "77.594634",
            "location_source": "gps",
            "gps_accuracy_meters": "14.2",
        },
        content_type="multipart/form-data",
    )
    assert r_gps.status_code == 201
    gps_rep = r_gps.get_json()["report"]
    assert gps_rep["location_source"] == "gps"
    assert gps_rep["gps_accuracy_meters"] == 14.2
    assert gps_rep["latitude"] == pytest.approx(12.971612)
    assert gps_rep["longitude"] == pytest.approx(77.594634)

    # 2. Manual map/address fallback persisted and explicitly labeled manual
    r_man = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((180, 70, 30)), "manual.png", "image/png"),
            "latitude": "12.935200",
            "longitude": "77.624500",
            "location_source": "manual_address",
            "manual_address": "South Market Road Gate 2",
        },
        content_type="multipart/form-data",
    )
    assert r_man.status_code == 201
    man_rep = r_man.get_json()["report"]
    assert man_rep["location_source"] == "manual_address"
    assert man_rep["manual_address"] == "South Market Road Gate 2"
    assert man_rep["area_name"] == "South Market District (Sample)"

    # 3. Invalid location_source or missing coordinates rejected cleanly
    bad_src = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((40, 40, 40)), "bad.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
            "location_source": "fabricated_guess",
        },
        content_type="multipart/form-data",
    )
    assert bad_src.status_code == 400


def test_collection_review_lock_resubmit_and_task_detail_rbac(client):
    north_hdrs = auth_headers(client, "north.manager@example.local", "ManagerPass!123")
    south_hdrs = auth_headers(client, "south.manager@example.local", "ManagerPass!123")
    north_col_hdrs = auth_headers(client, "collector.north@example.local", "CollectorPass!123")
    south_col_hdrs = auth_headers(client, "collector.south@example.local", "CollectorPass!123")
    admin_hdrs = auth_headers(client, "admin@example.local", "AdminPass!123")

    rep = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((65, 25, 95)), "rep.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
        },
        content_type="multipart/form-data",
    ).get_json()["report"]

    col_id = client.get("/api/suboffice/overview", headers=north_hdrs).get_json()["collectors"][0]["id"]
    task_id = client.post(
        "/api/suboffice/tasks",
        json={"report_id": rep["id"], "collector_id": col_id},
        headers=north_hdrs,
    ).get_json()["task"]["id"]

    # Task detail endpoints enforce RBAC
    assert client.get(f"/api/collector/tasks/{task_id}", headers=north_col_hdrs).status_code == 200
    assert client.get(f"/api/collector/tasks/{task_id}", headers=south_col_hdrs).status_code == 403
    assert client.get(f"/api/suboffice/tasks/{task_id}", headers=north_hdrs).status_code == 200
    assert client.get(f"/api/suboffice/tasks/{task_id}", headers=south_hdrs).status_code == 403
    assert client.get(f"/api/admin/tasks/{task_id}", headers=admin_hdrs).status_code == 200

    # Malformed IDs return 400 rather than 500
    assert (
        client.post(
            "/api/suboffice/tasks",
            json={"report_id": "abc", "collector_id": col_id},
            headers=north_hdrs,
        ).status_code
        == 400
    )

    # First collection photo routes to Awaiting Local Authority Review
    same_photo_bytes = make_png_bytes((200, 200, 200), size=(96, 96)).getvalue()
    first = client.post(
        f"/api/collector/tasks/{task_id}/collect",
        data={"photo": (io.BytesIO(same_photo_bytes), "attempt1.png", "image/png")},
        content_type="multipart/form-data",
        headers=north_col_hdrs,
    )
    assert first.status_code == 200
    assert first.get_json()["task"]["status"] == "Awaiting Local Authority Review"

    # Re-uploading while task is Awaiting Local Authority Review is rejected cleanly (400)
    dup_submit = client.post(
        f"/api/collector/tasks/{task_id}/collect",
        data={"photo": (io.BytesIO(same_photo_bytes), "attempt1_copy.png", "image/png")},
        content_type="multipart/form-data",
        headers=north_col_hdrs,
    )
    assert dup_submit.status_code == 400

    # Local Authority returns the task, unlocking resubmission
    returned = client.post(
        f"/api/suboffice/tasks/{task_id}/review",
        json={"decision": "return", "reason": "Need clearer wide-angle bin photo."},
        headers=north_hdrs,
    )
    assert returned.status_code == 200
    assert returned.get_json()["task"]["status"] == "Returned to Staff"

    resubmit = client.post(
        f"/api/collector/tasks/{task_id}/collect",
        data={"photo": (make_png_bytes((220, 220, 220), size=(96, 96)), "attempt2.png", "image/png")},
        content_type="multipart/form-data",
        headers=north_col_hdrs,
    )
    assert resubmit.status_code == 200
    assert resubmit.get_json()["task"]["status"] == "Awaiting Local Authority Review"


def test_security_headers_rate_limiting_and_production_secret_guard(tmp_path, monkeypatch):
    # 1. Production config refuses default insecure secrets when FLASK_ENV=production
    monkeypatch.setenv("FLASK_ENV", "production")
    with pytest.raises(RuntimeError):
        create_app(ProductionConfig)

    # 2. Security headers and rate limiting work when enabled
    class RateLimitTestConfig(TestConfig):
        RATE_LIMIT_ENABLED = True
        UPLOAD_FOLDER = str(tmp_path / "uploads")

    reset_rate_limiter()
    rl_app = create_app(RateLimitTestConfig)
    with rl_app.app_context():
        seed_development_data()
        rl_client = rl_app.test_client()
        for _ in range(20):
            resp = rl_client.post(
                "/api/auth/login",
                json={"email": "citizen@example.local", "password": "wrong-password"},
            )
            assert resp.status_code == 401
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert resp.headers.get("X-Frame-Options") == "DENY"
            assert resp.headers.get("Cache-Control") == "no-store"

        # 21st request within 60s hits sliding-window rate limit
        throttled = rl_client.post(
            "/api/auth/login",
            json={"email": "citizen@example.local", "password": "wrong-password"},
        )
        assert throttled.status_code == 429
    reset_rate_limiter()


def test_sqlite_migrations_upgrade_legacy_schema(tmp_path):
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_db)
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT, password_hash TEXT, role TEXT)")
    conn.execute("CREATE TABLE waste_reports (id INTEGER PRIMARY KEY, public_id TEXT, latitude REAL, longitude REAL)")
    conn.execute("CREATE TABLE collection_tasks (id INTEGER PRIMARY KEY, report_id INTEGER, collector_id INTEGER)")
    conn.execute("CREATE TABLE task_photo_attempts (id INTEGER PRIMARY KEY, task_id INTEGER, report_id INTEGER)")
    conn.commit()
    conn.close()

    class LegacyMigrateConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{legacy_db.as_posix()}"
        UPLOAD_FOLDER = str(tmp_path / "uploads")

    migrated_app = create_app(LegacyMigrateConfig)
    with migrated_app.app_context():
        cols_wr = {
            r[1]
            for r in db.session.execute(db.text("PRAGMA table_info(waste_reports)")).fetchall()
        }
        assert {"location_source", "gps_accuracy_meters", "manual_address", "client_captured_at", "ai_analyzed_at"}.issubset(cols_wr)

        cols_pa = {
            r[1]
            for r in db.session.execute(db.text("PRAGMA table_info(task_photo_attempts)")).fetchall()
        }
        assert {"image_sha256", "ai_predicted_class", "ai_model_version", "ai_is_validated", "ai_analyzed_at"}.issubset(cols_pa)
