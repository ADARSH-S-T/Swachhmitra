from app.models import AuditLog, User
from conftest import auth_headers, make_png_bytes


def test_passwords_are_hashed_and_rbac_enforced(client):
    admin_user = User.query.filter_by(email="admin@example.local").first()
    assert admin_user.password_hash != "AdminPass!123"
    assert admin_user.check_password("AdminPass!123")

    # Unauthenticated access blocked
    assert client.get("/api/admin/users").status_code == 401

    # Collector cannot access admin or suboffice routes
    col_hdrs = auth_headers(client, "collector.north@example.local", "CollectorPass!123")
    assert client.get("/api/admin/users", headers=col_hdrs).status_code == 403
    assert client.get("/api/suboffice/overview", headers=col_hdrs).status_code == 403


def test_suboffice_isolation_and_collector_completion_flow(client):
    # Public submits report in North area
    rep_resp = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes(), "north_bin.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
            "description": "Bin needs pickup",
        },
        content_type="multipart/form-data",
    )
    assert rep_resp.status_code == 201
    report = rep_resp.get_json()["report"]

    north_hdrs = auth_headers(client, "north.manager@example.local", "ManagerPass!123")
    south_hdrs = auth_headers(client, "south.manager@example.local", "ManagerPass!123")
    north_col_hdrs = auth_headers(client, "collector.north@example.local", "CollectorPass!123")
    south_col_hdrs = auth_headers(client, "collector.south@example.local", "CollectorPass!123")

    north_overview = client.get("/api/suboffice/overview", headers=north_hdrs).get_json()
    north_collector_id = north_overview["collectors"][0]["id"]

    # South manager cannot assign North report
    cross_assign = client.post(
        "/api/suboffice/tasks",
        json={"report_id": report["id"], "collector_id": north_collector_id},
        headers=south_hdrs,
    )
    assert cross_assign.status_code == 403

    # North manager assigns North collector
    assign_resp = client.post(
        "/api/suboffice/tasks",
        json={
            "report_id": report["id"],
            "collector_id": north_collector_id,
            "assignment_notes": "Handle on morning route",
        },
        headers=north_hdrs,
    )
    assert assign_resp.status_code == 201
    task_id = assign_resp.get_json()["task"]["id"]

    # South collector cannot update North collector's task
    cross_update = client.patch(
        f"/api/collector/tasks/{task_id}/status",
        json={"status": "Collected"},
        headers=south_col_hdrs,
    )
    assert cross_update.status_code == 403

    # North collector updates to In Progress, then submits Collected (photo required)
    prog_resp = client.patch(
        f"/api/collector/tasks/{task_id}/status",
        json={"status": "In Progress"},
        headers=north_col_hdrs,
    )
    assert prog_resp.status_code == 200
    assert prog_resp.get_json()["task"]["status"] == "In Progress"

    # Attempt without photo is rejected
    no_photo_resp = client.patch(
        f"/api/collector/tasks/{task_id}/status",
        json={"status": "Collected"},
        headers=north_col_hdrs,
    )
    assert no_photo_resp.status_code == 400

    # Attempt 1 with photo when empty-bin verifier is in manual_review / not validated -> Awaiting Local Authority Review
    done_resp = client.patch(
        f"/api/collector/tasks/{task_id}/status",
        data={
            "status": "Collected",
            "completion_note": "Bin emptied cleanly",
            "photo": (make_png_bytes((50, 200, 90)), "done.png", "image/png"),
        },
        content_type="multipart/form-data",
        headers=north_col_hdrs,
    )
    assert done_resp.status_code == 200
    done_task = done_resp.get_json()["task"]
    assert done_task["status"] == "Awaiting Local Authority Review"
    assert done_task["completion_photo_url"] is not None

    # North Local Authority approves completion -> Completed
    review_resp = client.post(
        f"/api/suboffice/tasks/{task_id}/review",
        json={"decision": "approve", "reason": "Verified clean"},
        headers=north_hdrs,
    )
    assert review_resp.status_code == 200
    assert review_resp.get_json()["task"]["status"] == "Completed"

    # Public tracking reflects Completed status and completion timestamp
    track_resp = client.get(f"/api/public/reports/{report['public_id']}")
    assert track_resp.status_code == 200
    assert track_resp.get_json()["report"]["status"] == "completed"
    assert track_resp.get_json()["report"]["completed_at"] is not None

    # Audit log captured all key transitions
    actions = {entry.action for entry in AuditLog.query.all()}
    assert {
        "REPORT_SUBMITTED",
        "ASSIGN_TASK",
        "UPDATE_TASK_STATUS",
        "MANUAL_REVIEW_TASK",
    }.issubset(actions)
