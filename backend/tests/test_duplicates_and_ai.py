from app.extensions import db
from app.models import DuplicateCandidate, WasteReport
from conftest import auth_headers, make_png_bytes


def test_duplicate_detection_and_admin_review_workflow(client):
    # First report
    r1 = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((30, 140, 50)), "bin1.png", "image/png"),
            "latitude": "12.971600",
            "longitude": "77.594600",
            "description": "First report",
        },
        content_type="multipart/form-data",
    )
    assert r1.status_code == 201
    assert r1.get_json()["duplicate_flagged"] is False
    p1_id = r1.get_json()["report"]["public_id"]

    # Exact duplicate image submitted -> blocked with 409 and existing report reference
    r_exact = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((30, 140, 50)), "renamed_copy.png", "image/png"),
            "latitude": "12.971650",
            "longitude": "77.594620",
            "description": "Exact duplicate",
        },
        content_type="multipart/form-data",
    )
    assert r_exact.status_code == 409
    assert r_exact.get_json()["existing_report"]["public_id"] == p1_id
    assert WasteReport.query.count() == 1

    # Slightly varied (near-duplicate perceptual match) within 20m -> blocked unless confirmed distinct
    r_near = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((32, 141, 52)), "bin2.png", "image/png"),
            "latitude": "12.971650",
            "longitude": "77.594620",
            "description": "Nearby similar report",
        },
        content_type="multipart/form-data",
    )
    assert r_near.status_code == 409

    # User explicitly confirms it is a different environmental issue -> saved + flagged for admin review
    r2 = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((32, 141, 52)), "bin2.png", "image/png"),
            "latitude": "12.971650",
            "longitude": "77.594620",
            "description": "Confirmed separate bin nearby",
            "confirm_different_issue": "true",
        },
        content_type="multipart/form-data",
    )
    assert r2.status_code == 201
    assert r2.get_json()["duplicate_flagged"] is True
    assert WasteReport.query.count() == 2

    # Third report ~4km away -> not a duplicate
    r3 = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((190, 40, 40)), "bin3.png", "image/png"),
            "latitude": "12.935200",
            "longitude": "77.624500",
        },
        content_type="multipart/form-data",
    )
    assert r3.status_code == 201
    assert r3.get_json()["duplicate_flagged"] is False

    admin_hdrs = auth_headers(client, "admin@example.local", "AdminPass!123")
    dups_resp = client.get("/api/admin/duplicates?review_status=pending", headers=admin_hdrs)
    assert dups_resp.status_code == 200
    dups = dups_resp.get_json()["duplicates"]
    assert len(dups) == 1
    cand_id = dups[0]["id"]
    assert dups[0]["distance_meters"] < 20.0

    review_resp = client.post(
        f"/api/admin/duplicates/{cand_id}/review",
        json={"decision": "confirmed_duplicate", "note": "Same bin verified"},
        headers=admin_hdrs,
    )
    assert review_resp.status_code == 200
    assert review_resp.get_json()["duplicate"]["review_status"] == "confirmed_duplicate"
    assert db.session.get(DuplicateCandidate, cand_id).review_status == "confirmed_duplicate"
    assert WasteReport.query.count() == 3


def test_ai_placeholder_and_failure_fallback(app, client):
    app.config["AI_PROVIDER_MODE"] = "placeholder"
    r_placeholder = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes(), "p.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
        },
        content_type="multipart/form-data",
    )
    assert r_placeholder.status_code == 201
    ai_info = r_placeholder.get_json()["report"]["ai_analysis"]
    assert ai_info["status"] == "completed"
    assert ai_info["is_placeholder"] is True

    # Misconfigured custom model fails safely while still saving report when not gated
    app.config["AI_PROVIDER_MODE"] = "custom"
    app.config["AI_MODEL_CLASS"] = "nonexistent.module.Model"
    r_failed = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((200, 120, 40)), "f.png", "image/png"),
            "latitude": "12.9352",
            "longitude": "77.6245",
        },
        content_type="multipart/form-data",
    )
    assert r_failed.status_code == 201
    assert r_failed.get_json()["report"]["ai_analysis"]["status"] == "failed"
