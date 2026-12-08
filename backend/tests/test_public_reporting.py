import io
from conftest import make_png_bytes


def test_public_report_submission_and_lookup(client):
    resp = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes(), "overflow_bin.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
            "description": "Overflowing bin near Central Plaza",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    payload = resp.get_json()
    report = payload["report"]

    assert report["public_id"].startswith("WR-")
    assert report["status"] == "reported"
    assert report["area_name"] == "Central Plaza Ward (Sample)"
    assert report["sub_office_name"] == "North Zone Sanitation Sub-Office"
    assert report["ai_analysis"]["status"] == "unavailable"
    assert report["ai_analysis"]["is_placeholder"] is False

    # Status lookup
    track_resp = client.get(f"/api/public/reports/{report['public_id']}")
    assert track_resp.status_code == 200
    assert track_resp.get_json()["report"]["public_id"] == report["public_id"]

    # Media fetch
    media_resp = client.get(report["image_url"])
    assert media_resp.status_code == 200
    media_resp.close()


def test_public_report_rejects_video_and_invalid_inputs(client):
    vid_resp = client.post(
        "/api/public/reports",
        data={
            "video": (io.BytesIO(b"fake mp4 data"), "clip.mp4", "video/mp4"),
            "latitude": "12.9716",
            "longitude": "77.5946",
        },
        content_type="multipart/form-data",
    )
    assert vid_resp.status_code == 400
    assert "later phase" in vid_resp.get_json()["error"].lower()

    spoof_resp = client.post(
        "/api/public/reports",
        data={
            "photo": (io.BytesIO(b"not really an image"), "bad.jpg", "image/jpeg"),
            "latitude": "12.9716",
            "longitude": "77.5946",
        },
        content_type="multipart/form-data",
    )
    assert spoof_resp.status_code == 400

    bad_coord_resp = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes(), "bin.png", "image/png"),
            "latitude": "95.0",
            "longitude": "77.5946",
        },
        content_type="multipart/form-data",
    )
    assert bad_coord_resp.status_code == 400


def test_media_path_traversal_is_blocked(client):
    resp = client.get("/api/public/media/../../app/config.py")
    assert resp.status_code == 404


def test_public_dashboard_filters_and_privacy(client):
    client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes(), "north.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
            "description": "North gate bin",
        },
        content_type="multipart/form-data",
    )
    client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((150, 30, 30)), "south.png", "image/png"),
            "latitude": "12.9352",
            "longitude": "77.6245",
            "description": "South market bin",
        },
        content_type="multipart/form-data",
    )

    list_resp = client.get("/api/public/reports?search=North")
    assert list_resp.status_code == 200
    body = list_resp.get_json()
    assert body["count"] == 1
    assert "North gate bin" in body["reports"][0]["description"]

    # Ensure public filters omit private contact details
    filters_resp = client.get("/api/public/filters")
    assert filters_resp.status_code == 200
    for so in filters_resp.get_json()["sub_offices"]:
        assert "contact_email" not in so
        assert "contact_phone" not in so


def test_public_report_accepts_camera_jpeg_capture(client):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (40, 110, 160)).save(buf, format="JPEG")
    buf.seek(0)

    resp = client.post(
        "/api/public/reports",
        data={
            "photo": (buf, "waste-camera-123.jpg", "image/jpg"),
            "latitude": "12.9716",
            "longitude": "77.5946",
            "description": "Captured from camera",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    report = resp.get_json()["report"]
    assert report["image_url"].endswith(".jpg")


def test_public_stats_returns_real_database_totals(client):
    before = client.get("/api/public/stats")
    assert before.status_code == 200
    before_json = before.get_json()
    assert before_json["total_reports"] == 0
    assert before_json["in_progress_reports"] == 0
    assert before_json["resolved_reports"] == 0
    assert before_json["service_areas"] >= 1
    assert before_json["local_authorities"] >= 1

    created = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((20, 120, 40)), "stats_test.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
            "description": "Stats increment check",
        },
        content_type="multipart/form-data",
    )
    assert created.status_code == 201

    after = client.get("/api/public/stats")
    assert after.status_code == 200
    after_json = after.get_json()
    assert after_json["total_reports"] == 1
    assert after_json["in_progress_reports"] == 1
    assert after_json["resolved_reports"] == 0
    assert "reports" not in after_json
