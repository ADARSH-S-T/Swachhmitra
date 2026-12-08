from app.extensions import db
from app.models import AuditLog, SubOffice, User, WasteReport
from conftest import auth_headers, make_png_bytes


def test_common_login_invalid_role_and_registration_controls(client):
    # 1. All seeded roles authenticate on the single common /api/auth/login endpoint
    for email, pwd, expected_role in [
        ("admin@example.local", "AdminPass!123", "admin"),
        ("north.manager@example.local", "ManagerPass!123", "sub_office"),
        ("collector.north@example.local", "CollectorPass!123", "collector"),
        ("citizen@example.local", "CitizenPass!123", "citizen"),
    ]:
        res = client.post("/api/auth/login", json={"email": email, "password": pwd})
        assert res.status_code == 200
        assert res.get_json()["user"]["role"] == expected_role

    # 2. Account without a valid role is denied login and dashboard access
    invalid_user = User(
        name="No Role User",
        email="norole@example.local",
        role="unassigned",
        is_active=True,
    )
    invalid_user.set_password("NoRolePass!123")
    db.session.add(invalid_user)
    db.session.commit()

    bad_login = client.post(
        "/api/auth/login",
        json={"email": "norole@example.local", "password": "NoRolePass!123"},
    )
    assert bad_login.status_code == 403
    assert "no assigned role" in bad_login.get_json()["error"].lower()

    # 3. Citizen registration works, but privileged role escalation is blocked
    reg_bad = client.post(
        "/api/auth/register",
        json={
            "name": "Sneaky Admin",
            "email": "sneaky@example.local",
            "password": "Password123!",
            "role": "admin",
        },
    )
    assert reg_bad.status_code == 403

    reg_ok = client.post(
        "/api/auth/register",
        json={
            "name": "Resident Priya",
            "email": "priya@example.local",
            "password": "Password123!",
        },
    )
    assert reg_ok.status_code == 201
    assert reg_ok.get_json()["user"]["role"] == "citizen"

    # 4. Super-admin can create an admin, non-super-admin cannot
    super_hdrs = auth_headers(client, "admin@example.local", "AdminPass!123")
    new_admin_res = client.post(
        "/api/admin/users",
        json={
            "name": "Regular Admin",
            "email": "regadmin@example.local",
            "password": "Password123!",
            "role": "admin",
        },
        headers=super_hdrs,
    )
    assert new_admin_res.status_code == 201
    assert new_admin_res.get_json()["user"]["is_super_admin"] is False

    reg_admin_hdrs = auth_headers(client, "regadmin@example.local", "Password123!")
    blocked_admin_create = client.post(
        "/api/admin/users",
        json={
            "name": "Another Admin",
            "email": "another.admin@example.local",
            "password": "Password123!",
            "role": "admin",
        },
        headers=reg_admin_hdrs,
    )
    assert blocked_admin_create.status_code == 403


def test_local_authority_staff_creation_and_isolation(client):
    north_hdrs = auth_headers(client, "north.manager@example.local", "ManagerPass!123")
    south_hdrs = auth_headers(client, "south.manager@example.local", "ManagerPass!123")
    south_office = SubOffice.query.filter_by(code="SO-SOUTH").first()

    # Local Authority cannot create admin, sub_office, or staff in another authority
    bad_role = client.post(
        "/api/suboffice/staff",
        json={
            "name": "Illegal Mgr",
            "email": "illegal.mgr@example.local",
            "password": "Password123!",
            "role": "sub_office",
        },
        headers=north_hdrs,
    )
    assert bad_role.status_code == 403

    bad_office = client.post(
        "/api/suboffice/staff",
        json={
            "name": "Cross Staff",
            "email": "cross.staff@example.local",
            "password": "Password123!",
            "sub_office_id": south_office.id,
        },
        headers=north_hdrs,
    )
    assert bad_office.status_code == 403

    # Local Authority can create collector under its own authority
    ok_staff = client.post(
        "/api/suboffice/staff",
        json={
            "name": "North Staff Jordan",
            "email": "jordan.north@example.local",
            "password": "Password123!",
        },
        headers=north_hdrs,
    )
    assert ok_staff.status_code == 201
    created_staff = ok_staff.get_json()["staff"]
    assert created_staff["role"] == "collector"

    # South authority cannot deactivate North authority's staff
    cross_toggle = client.patch(
        f"/api/suboffice/staff/{created_staff['id']}",
        json={"is_active": False},
        headers=south_hdrs,
    )
    assert cross_toggle.status_code == 403

    # Audit log recorded staff creation
    assert AuditLog.query.filter_by(action="CREATE_STAFF").count() >= 1


def test_manual_collection_review_completion_and_citizen_tracking(client):
    citizen_hdrs = auth_headers(client, "citizen@example.local", "CitizenPass!123")
    north_hdrs = auth_headers(client, "north.manager@example.local", "ManagerPass!123")
    north_col_hdrs = auth_headers(client, "collector.north@example.local", "CollectorPass!123")
    other_citizen_reg = client.post(
        "/api/auth/register",
        json={
            "name": "Other Citizen",
            "email": "other.citizen@example.local",
            "password": "Password123!",
        },
    )
    assert other_citizen_reg.status_code == 201
    other_cit_hdrs = auth_headers(client, "other.citizen@example.local", "Password123!")

    # Citizen submits report
    sub = client.post(
        "/api/citizen/reports",
        data={
            "photo": (make_png_bytes((25, 110, 60)), "street_bin.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
            "description": "Overflowing bin near park",
        },
        content_type="multipart/form-data",
        headers=citizen_hdrs,
    )
    assert sub.status_code == 201
    report = sub.get_json()["report"]

    # Other citizen cannot view private citizen tracking endpoint
    assert (
        client.get(f"/api/citizen/reports/{report['public_id']}", headers=other_cit_hdrs).status_code
        == 403
    )

    # Local Authority assigns task
    overview = client.get("/api/suboffice/overview", headers=north_hdrs).get_json()
    collector_id = overview["collectors"][0]["id"]
    assign = client.post(
        "/api/suboffice/tasks",
        json={"report_id": report["id"], "collector_id": collector_id},
        headers=north_hdrs,
    )
    assert assign.status_code == 201
    task_id = assign.get_json()["task"]["id"]

    # Duplicate task creation on same report is blocked (409)
    dup_assign = client.post(
        "/api/suboffice/tasks",
        json={"report_id": report["id"], "collector_id": collector_id},
        headers=north_hdrs,
    )
    assert dup_assign.status_code == 409

    # Staff sees auto-populated report_public_id on My Assigned Tasks
    my_tasks = client.get("/api/collector/tasks", headers=north_col_hdrs).get_json()["tasks"]
    assert len(my_tasks) == 1
    assert my_tasks[0]["report_public_id"] == report["public_id"]

    # Staff cannot directly mark Completed without AI verification or manual approval
    direct_complete = client.patch(
        f"/api/collector/tasks/{task_id}/status",
        json={"status": "Completed"},
        headers=north_col_hdrs,
    )
    assert direct_complete.status_code == 403

    # Admin cannot arbitrarily mark report Completed via PATCH
    admin_hdrs = auth_headers(client, "admin@example.local", "AdminPass!123")
    admin_bypass = client.patch(
        f"/api/admin/reports/{report['id']}",
        json={"status": "completed"},
        headers=admin_hdrs,
    )
    assert admin_bypass.status_code == 400

    # Collector photo upload always routes to Local Authority manual review (no AI auto-completion)
    collect = client.post(
        f"/api/collector/tasks/{task_id}/collect",
        data={
            "photo": (make_png_bytes((220, 220, 220)), "clean_bin.png", "image/png"),
            "completion_note": "Bin cleaned",
        },
        content_type="multipart/form-data",
        headers=north_col_hdrs,
    )
    assert collect.status_code == 200
    collect_payload = collect.get_json()
    assert collect_payload["task"]["status"] == "Awaiting Local Authority Review"
    assert "verification" not in collect_payload
    assert "ai_predicted_class" not in collect_payload["attempt"]
    assert "ai_confidence" not in collect_payload["attempt"]

    # Local Authority approves completion -> Completed
    approve = client.post(
        f"/api/suboffice/tasks/{task_id}/review",
        json={"decision": "approve", "reason": "Verified clean site photo."},
        headers=north_hdrs,
    )
    assert approve.status_code == 200
    assert approve.get_json()["task"]["status"] == "Completed"

    # Citizen tracking shows Completed status, clean-bin photo, completion time, and NO staff PII
    track = client.get(f"/api/citizen/reports/{report['public_id']}", headers=citizen_hdrs)
    assert track.status_code == 200
    tracked = track.get_json()["report"]
    assert tracked["status"] == "completed"
    assert tracked["completed_at"] is not None
    assert tracked["completion_photo_url"].startswith("/api/media/completions/")
    assert "collector_name" not in tracked

    # Protected clean-bin photo accessible by owning citizen, blocked for other citizen & public
    assert client.get(tracked["completion_photo_url"], headers=other_cit_hdrs).status_code == 403
    assert client.get(tracked["completion_photo_url"]).status_code == 401
    own_photo_res = client.get(tracked["completion_photo_url"], headers=citizen_hdrs)
    assert own_photo_res.status_code == 200
    own_photo_res.close()


def test_manual_review_return_and_resubmission_workflow(client):
    north_hdrs = auth_headers(client, "north.manager@example.local", "ManagerPass!123")
    north_col_hdrs = auth_headers(client, "collector.north@example.local", "CollectorPass!123")
    south_hdrs = auth_headers(client, "south.manager@example.local", "ManagerPass!123")

    r2 = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((20, 40, 90)), "r2.png", "image/png"),
            "latitude": "12.9720",
            "longitude": "77.5950",
        },
        content_type="multipart/form-data",
    ).get_json()["report"]

    collector_id = client.get("/api/suboffice/overview", headers=north_hdrs).get_json()["collectors"][0]["id"]
    t2_id = client.post(
        "/api/suboffice/tasks",
        json={"report_id": r2["id"], "collector_id": collector_id},
        headers=north_hdrs,
    ).get_json()["task"]["id"]

    # Attempt 1 routes directly to Awaiting Local Authority Review
    b1 = client.post(
        f"/api/collector/tasks/{t2_id}/collect",
        data={"photo": (make_png_bytes((77, 88, 99)), "b1.png", "image/png")},
        content_type="multipart/form-data",
        headers=north_col_hdrs,
    )
    assert b1.status_code == 200
    assert b1.get_json()["task"]["status"] == "Awaiting Local Authority Review"
    assert len(b1.get_json()["task"]["photo_attempts"]) == 1

    # Staff cannot submit another photo while awaiting manual review
    blocked_while_review = client.post(
        f"/api/collector/tasks/{t2_id}/collect",
        data={"photo": (make_png_bytes((111, 112, 113)), "b2.png", "image/png")},
        content_type="multipart/form-data",
        headers=north_col_hdrs,
    )
    assert blocked_while_review.status_code == 400

    # South authority cannot review North's task
    cross_rev = client.post(
        f"/api/suboffice/tasks/{t2_id}/review",
        json={"decision": "approve"},
        headers=south_hdrs,
    )
    assert cross_rev.status_code == 403

    # Return without reason is rejected
    no_reason = client.post(
        f"/api/suboffice/tasks/{t2_id}/review",
        json={"decision": "return", "reason": "   "},
        headers=north_hdrs,
    )
    assert no_reason.status_code == 400

    # Return with required reason -> Returned to Staff, preserving Attempt 1
    ret_res = client.post(
        f"/api/suboffice/tasks/{t2_id}/review",
        json={"decision": "return", "reason": "Trash bags still visible beside the bin."},
        headers=north_hdrs,
    )
    assert ret_res.status_code == 200
    ret_task = ret_res.get_json()["task"]
    assert ret_task["status"] == "Returned to Staff"
    assert len(ret_task["photo_attempts"]) == 1
    assert ret_task["review_reason"] == "Trash bags still visible beside the bin."

    # Staff re-submits after return -> routes to Awaiting Local Authority Review (Attempt 2)
    resub = client.post(
        f"/api/collector/tasks/{t2_id}/collect",
        data={"photo": (make_png_bytes((150, 160, 170)), "b2_fixed.png", "image/png")},
        content_type="multipart/form-data",
        headers=north_col_hdrs,
    )
    assert resub.status_code == 200
    assert resub.get_json()["task"]["status"] == "Awaiting Local Authority Review"
    assert len(resub.get_json()["task"]["photo_attempts"]) == 2

    # Local Authority approves completion -> Completed
    app_res = client.post(
        f"/api/suboffice/tasks/{t2_id}/review",
        json={"decision": "approve", "reason": "Surrounding bags cleared and confirmed."},
        headers=north_hdrs,
    )
    assert app_res.status_code == 200
    assert app_res.get_json()["task"]["status"] == "Completed"
    assert app_res.get_json()["task"]["completed_at"] is not None


def test_citizen_contributions_exclude_rejected_and_duplicates(client):
    cit_hdrs = auth_headers(client, "citizen@example.local", "CitizenPass!123")
    admin_hdrs = auth_headers(client, "admin@example.local", "AdminPass!123")

    # Accepted report 1
    rep1 = client.post(
        "/api/citizen/reports",
        data={
            "photo": (make_png_bytes((40, 80, 120)), "c1.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
        },
        content_type="multipart/form-data",
        headers=cit_hdrs,
    ).get_json()["report"]

    # Nearby similar overridden -> flagged duplicate candidate -> admin confirms duplicate
    rep2 = client.post(
        "/api/citizen/reports",
        data={
            "photo": (make_png_bytes((41, 81, 121)), "c2.png", "image/png"),
            "latitude": "12.97162",
            "longitude": "77.59462",
            "confirm_different_issue": "true",
        },
        content_type="multipart/form-data",
        headers=cit_hdrs,
    ).get_json()["report"]

    dups = client.get("/api/admin/duplicates?review_status=pending", headers=admin_hdrs).get_json()["duplicates"]
    cand_id = next(d["id"] for d in dups if d["report_id"] == rep2["id"])
    client.post(
        f"/api/admin/duplicates/{cand_id}/review",
        json={"decision": "confirmed_duplicate"},
        headers=admin_hdrs,
    )

    # Also add a rejected report row owned by citizen
    rejected = WasteReport(
        citizen_id=User.query.filter_by(email="citizen@example.local").first().id,
        latitude=12.9716,
        longitude=77.5946,
        status="rejected",
        eligibility_status="rejected",
    )
    db.session.add(rejected)
    db.session.commit()

    contrib = client.get("/api/citizen/contributions", headers=cit_hdrs).get_json()
    summary = contrib["summary"]
    assert summary["accepted_reports"] == 1
    assert summary["completed_reports"] == 0
    assert summary["excluded_reports"] == 2
    assert rep1["public_id"].startswith("WR-")


def test_collection_photo_validation_and_manual_review_enforcement(client):
    import io

    north_hdrs = auth_headers(client, "north.manager@example.local", "ManagerPass!123")
    north_col_hdrs = auth_headers(client, "collector.north@example.local", "CollectorPass!123")
    admin_hdrs = auth_headers(client, "admin@example.local", "AdminPass!123")

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json()["collection_verification_mode"] == "manual_review_only"
    assert client.get("/api/admin/empty-bin-verifier", headers=admin_hdrs).status_code == 404

    report = client.post(
        "/api/public/reports",
        data={
            "photo": (make_png_bytes((30, 80, 120)), "site.png", "image/png"),
            "latitude": "12.9716",
            "longitude": "77.5946",
        },
        content_type="multipart/form-data",
    ).get_json()["report"]
    col_id = client.get("/api/suboffice/overview", headers=north_hdrs).get_json()["collectors"][0]["id"]
    task_id = client.post(
        "/api/suboffice/tasks",
        json={"report_id": report["id"], "collector_id": col_id},
        headers=north_hdrs,
    ).get_json()["task"]["id"]

    # Corrupt/non-image uploads are rejected cleanly with 400
    bad_upload = client.post(
        f"/api/collector/tasks/{task_id}/collect",
        data={"photo": (io.BytesIO(b"not-an-image"), "bad.png", "image/png")},
        content_type="multipart/form-data",
        headers=north_col_hdrs,
    )
    assert bad_upload.status_code == 400

    # Deprecated Retry Required status is rejected
    retry_status = client.patch(
        f"/api/collector/tasks/{task_id}/status",
        json={"status": "Retry Required"},
        headers=north_col_hdrs,
    )
    assert retry_status.status_code == 400

