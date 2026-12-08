from collections import Counter
import json
from flask import Blueprint, g, jsonify, request
from ..auth import require_auth
from ..extensions import db
from ..models import Area, AuditLog, CollectionTask, DuplicateCandidate, SubOffice, User, WasteReport
from ..services.ai_service import apply_ai_analysis
from ..services.audit_service import record_audit_log
from ..services.duplicate_service import apply_duplicate_review
from ..services.geo_service import validate_coordinates
from ..services.priority_service import get_priority_settings, save_priority_settings
from ..services.task_service import (
    TaskServiceError,
    assign_collection_task,
    review_collection_task,
)
from ..utils.validators import error_response, parse_positive_int

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


# --- Sub-Offices ---

@admin_bp.get("/sub-offices")
@require_auth("admin")
def list_sub_offices():
    offices = SubOffice.query.order_by(SubOffice.name.asc()).all()
    return jsonify({"sub_offices": [so.to_dict() for so in offices]})


@admin_bp.post("/sub-offices")
@require_auth("admin")
def create_sub_office():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    code = (data.get("code") or "").strip().upper()

    if not name or not code:
        return error_response("Sub-office name and code are required.", 400)

    if SubOffice.query.filter((SubOffice.name == name) | (SubOffice.code == code)).first():
        return error_response("A sub-office with that name or code already exists.", 409)

    office = SubOffice(
        name=name,
        code=code,
        contact_email=(data.get("contact_email") or "").strip() or None,
        contact_phone=(data.get("contact_phone") or "").strip() or None,
        address=(data.get("address") or "").strip() or None,
    )
    db.session.add(office)
    db.session.flush()

    record_audit_log(
        action="CREATE_SUB_OFFICE",
        entity_type="SubOffice",
        entity_id=office.id,
        user_id=g.current_user.id,
        details={"name": office.name, "code": office.code},
    )
    db.session.commit()
    return jsonify({"sub_office": office.to_dict()}), 201


@admin_bp.patch("/sub-offices/<int:office_id>")
@require_auth("admin")
def update_sub_office(office_id: int):
    office = db.session.get(SubOffice, office_id)
    if not office:
        return error_response("Sub-office not found.", 404)

    data = request.get_json(silent=True) or {}
    if "name" in data and (data["name"] or "").strip():
        office.name = data["name"].strip()
    if "contact_email" in data:
        office.contact_email = (data["contact_email"] or "").strip() or None
    if "contact_phone" in data:
        office.contact_phone = (data["contact_phone"] or "").strip() or None
    if "address" in data:
        office.address = (data["address"] or "").strip() or None
    if "is_active" in data:
        office.is_active = bool(data["is_active"])

    record_audit_log(
        action="UPDATE_SUB_OFFICE",
        entity_type="SubOffice",
        entity_id=office.id,
        user_id=g.current_user.id,
        details={"is_active": office.is_active},
    )
    db.session.commit()
    return jsonify({"sub_office": office.to_dict()})


# --- Users ---

@admin_bp.get("/users")
@require_auth("admin")
def list_users():
    users = User.query.order_by(User.role.asc(), User.name.asc()).all()
    return jsonify({"users": [u.to_dict() for u in users]})


@admin_bp.post("/users")
@require_auth("admin")
def create_user():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    role = (data.get("role") or "").strip()
    phone = (data.get("phone") or "").strip() or None
    sub_office_id = data.get("sub_office_id")
    wants_super_admin = bool(data.get("is_super_admin", False))

    if not name or not email or not password:
        return error_response("Name, email, and password are required.", 400)
    if len(password) < 8:
        return error_response("Password must be at least 8 characters long.", 400)
    if role not in User.VALID_ROLES:
        return error_response(f"Invalid role '{role}'.", 400)
    if role == "admin" and not g.current_user.is_super_admin:
        return error_response(
            "Only a super-administrator can create another administrator account.", 403
        )
    if User.query.filter_by(email=email).first():
        return error_response("An account with this email already exists.", 409)

    if role in ("sub_office", "collector"):
        if not sub_office_id:
            return error_response(f"A sub-office must be selected for role '{role}'.", 400)
        if not db.session.get(SubOffice, sub_office_id):
            return error_response("Selected sub-office does not exist.", 404)
    else:
        sub_office_id = None

    user = User(
        name=name,
        email=email,
        role=role,
        is_super_admin=wants_super_admin if (role == "admin" and g.current_user.is_super_admin) else False,
        phone=phone,
        sub_office_id=sub_office_id,
        created_by_id=g.current_user.id,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    record_audit_log(
        action="CREATE_USER",
        entity_type="User",
        entity_id=user.id,
        user_id=g.current_user.id,
        details={
            "email": user.email,
            "role": user.role,
            "is_super_admin": user.is_super_admin,
            "sub_office_id": user.sub_office_id,
        },
    )
    db.session.commit()
    return jsonify({"user": user.to_dict()}), 201


@admin_bp.patch("/users/<int:user_id>")
@require_auth("admin")
def update_user(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        return error_response("User not found.", 404)

    data = request.get_json(silent=True) or {}
    if user.role == "admin" and not g.current_user.is_super_admin:
        return error_response(
            "Only a super-administrator can modify an administrator account.", 403
        )
    if ("role" in data and data["role"] == "admin") or ("is_super_admin" in data):
        if not g.current_user.is_super_admin:
            return error_response(
                "Only a super-administrator can grant administrator privileges.", 403
            )

    if "name" in data and (data["name"] or "").strip():
        user.name = data["name"].strip()
    if "phone" in data:
        user.phone = (data["phone"] or "").strip() or None
    if "role" in data and data["role"]:
        if data["role"] not in User.VALID_ROLES:
            return error_response(f"Invalid role '{data['role']}'.", 400)
        if user.id == g.current_user.id and data["role"] != "admin":
            return error_response("You cannot demote your own admin account.", 400)
        user.role = data["role"]
        if user.role in ("admin", "citizen"):
            user.sub_office_id = None
    if "is_super_admin" in data and user.role == "admin":
        if user.id == g.current_user.id and not data["is_super_admin"]:
            return error_response("You cannot revoke your own super-admin privilege.", 400)
        user.is_super_admin = bool(data["is_super_admin"])
    if "is_active" in data:
        if user.id == g.current_user.id and not data["is_active"]:
            return error_response("You cannot deactivate your own admin account.", 400)
        user.is_active = bool(data["is_active"])
    if "sub_office_id" in data and user.role in ("sub_office", "collector"):
        so_id = data["sub_office_id"]
        if not so_id or not db.session.get(SubOffice, so_id):
            return error_response("Valid sub_office_id is required.", 400)
        user.sub_office_id = so_id
    if data.get("password"):
        if len(data["password"]) < 8:
            return error_response("Password must be at least 8 characters long.", 400)
        user.set_password(data["password"])

    record_audit_log(
        action="UPDATE_USER",
        entity_type="User",
        entity_id=user.id,
        user_id=g.current_user.id,
        details={
            "role": user.role,
            "is_super_admin": user.is_super_admin,
            "is_active": user.is_active,
            "sub_office_id": user.sub_office_id,
        },
    )
    db.session.commit()
    return jsonify({"user": user.to_dict()})


# --- Areas ---

@admin_bp.get("/areas")
@require_auth("admin")
def list_areas():
    areas = Area.query.order_by(Area.name.asc()).all()
    return jsonify({"areas": [a.to_dict() for a in areas]})


@admin_bp.post("/areas")
@require_auth("admin")
def create_area():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    description = (data.get("description") or "").strip() or None
    boundary_type = (data.get("boundary_type") or "circle").strip().lower()
    sub_office_id = data.get("sub_office_id") or None

    if not name:
        return error_response("Area name is required.", 400)
    if Area.query.filter_by(name=name).first():
        return error_response("An area with this name already exists.", 409)
    if boundary_type not in Area.VALID_BOUNDARY_TYPES:
        return error_response("boundary_type must be 'circle' or 'polygon'.", 400)

    if sub_office_id is not None and not db.session.get(SubOffice, sub_office_id):
        return error_response("Assigned sub-office not found.", 404)

    center_lat = center_lng = radius_meters = geojson_text = None
    if boundary_type == "circle":
        try:
            center_lat, center_lng = validate_coordinates(
                data.get("center_lat"), data.get("center_lng")
            )
            radius_meters = float(data.get("radius_meters", 1500))
            if radius_meters <= 0:
                raise ValueError("radius_meters must be greater than 0.")
        except (TypeError, ValueError) as exc:
            return error_response(str(exc), 400)
    else:
        geojson_obj = data.get("geojson_boundary")
        if not isinstance(geojson_obj, dict) or geojson_obj.get("type") != "Polygon":
            return error_response(
                "Polygon area requires a valid GeoJSON Polygon in 'geojson_boundary'.", 400
            )
        geojson_text = json.dumps(geojson_obj)

    area = Area(
        name=name,
        description=description,
        boundary_type=boundary_type,
        center_lat=center_lat,
        center_lng=center_lng,
        radius_meters=radius_meters,
        geojson_boundary=geojson_text,
        sub_office_id=sub_office_id,
    )
    db.session.add(area)
    db.session.flush()

    record_audit_log(
        action="CREATE_AREA",
        entity_type="Area",
        entity_id=area.id,
        user_id=g.current_user.id,
        details={"name": area.name, "sub_office_id": area.sub_office_id},
    )
    db.session.commit()
    return jsonify({"area": area.to_dict()}), 201


@admin_bp.patch("/areas/<int:area_id>")
@require_auth("admin")
def update_area(area_id: int):
    area = db.session.get(Area, area_id)
    if not area:
        return error_response("Area not found.", 404)

    data = request.get_json(silent=True) or {}
    if "name" in data and (data["name"] or "").strip():
        area.name = data["name"].strip()
    if "description" in data:
        area.description = (data["description"] or "").strip() or None
    if "sub_office_id" in data:
        so_id = data["sub_office_id"] or None
        if so_id is not None and not db.session.get(SubOffice, so_id):
            return error_response("Sub-office not found.", 404)
        area.sub_office_id = so_id
        # Route unassigned reports in this area to the newly allocated sub-office
        if so_id is not None:
            WasteReport.query.filter(
                WasteReport.area_id == area.id, WasteReport.sub_office_id.is_(None)
            ).update({"sub_office_id": so_id})

    record_audit_log(
        action="ALLOCATE_AREA",
        entity_type="Area",
        entity_id=area.id,
        user_id=g.current_user.id,
        details={"sub_office_id": area.sub_office_id},
    )
    db.session.commit()
    return jsonify({"area": area.to_dict()})


# --- Reports & Assignments ---

@admin_bp.get("/reports")
@require_auth("admin")
def list_admin_reports():
    status = (request.args.get("status") or "").strip()
    query = WasteReport.query
    if status:
        query = query.filter(WasteReport.status == status)
    reports = query.order_by(WasteReport.created_at.desc()).limit(500).all()
    return jsonify({"reports": [r.to_internal_dict() for r in reports]})


@admin_bp.patch("/reports/<int:report_id>")
@require_auth("admin")
def update_admin_report(report_id: int):
    report = db.session.get(WasteReport, report_id)
    if not report:
        return error_response("Report not found.", 404)

    data = request.get_json(silent=True) or {}
    changes = {}

    if "status" in data and data["status"]:
        requested_status = data["status"]
        if requested_status not in WasteReport.VALID_STATUSES:
            return error_response(f"Invalid status '{requested_status}'.", 400)
        if requested_status in ("completed", "collected") and requested_status != report.status:
            return error_response(
                "Reports cannot be marked Collected or Completed directly; complete through the task photo & verification workflow.",
                400,
            )
        changes["previous_status"] = report.status
        report.status = requested_status
        changes["new_status"] = report.status

    if "area_id" in data:
        area_id = data["area_id"] or None
        if area_id is not None and not db.session.get(Area, area_id):
            return error_response("Area not found.", 404)
        report.area_id = area_id
        changes["area_id"] = area_id

    if "sub_office_id" in data:
        so_id = data["sub_office_id"] or None
        if so_id is not None and not db.session.get(SubOffice, so_id):
            return error_response("Sub-office not found.", 404)
        report.sub_office_id = so_id
        changes["sub_office_id"] = so_id

    record_audit_log(
        action="UPDATE_REPORT",
        entity_type="WasteReport",
        entity_id=report.public_id,
        user_id=g.current_user.id,
        details=changes,
    )
    db.session.commit()
    return jsonify({"report": report.to_internal_dict()})


@admin_bp.post("/reports/<int:report_id>/assign-task")
@require_auth("admin")
def admin_assign_task(report_id: int):
    report = db.session.get(WasteReport, report_id)
    if not report:
        return error_response("Report not found.", 404)

    data = request.get_json(silent=True) or {}
    try:
        collector_id = parse_positive_int(data.get("collector_id"), "collector_id")
    except ValueError as exc:
        return error_response(str(exc), 400)
    collector = db.session.get(User, collector_id)

    try:
        task = assign_collection_task(
            report=report,
            collector=collector,
            assigned_by=g.current_user,
            assignment_notes=data.get("assignment_notes"),
        )
    except TaskServiceError as exc:
        return error_response(str(exc), exc.status_code)

    db.session.commit()
    return jsonify({"task": task.to_dict()}), 201


@admin_bp.get("/tasks/<int:task_id>")
@require_auth("admin")
def admin_get_task_detail(task_id: int):
    task = db.session.get(CollectionTask, task_id)
    if not task:
        return error_response("Task not found.", 404)
    return jsonify({"task": task.to_dict()})


@admin_bp.post("/tasks/<int:task_id>/review")
@require_auth("admin")
def admin_review_task(task_id: int):
    task = db.session.get(CollectionTask, task_id)
    if not task:
        return error_response("Task not found.", 404)

    data = request.get_json(silent=True) or {}
    try:
        updated = review_collection_task(
            task=task,
            reviewer=g.current_user,
            decision=data.get("decision"),
            reason=data.get("reason"),
            enforced_sub_office_id=None,
        )
    except TaskServiceError as exc:
        return error_response(str(exc), exc.status_code)

    db.session.commit()
    return jsonify({"task": updated.to_dict()})


@admin_bp.get("/analytics")
@require_auth("admin")
def admin_analytics():
    """Return system-wide analytics for reports, tasks, and authorities."""
    reports = WasteReport.query.all()
    tasks = CollectionTask.query.all()
    sub_offices = SubOffice.query.order_by(SubOffice.name.asc()).all()
    users = User.query.all()

    status_counts = Counter(r.status for r in reports)
    priority_counts = Counter(r.priority or "NORMAL" for r in reports)
    category_counts = Counter(r.ai_category or "Unclassified" for r in reports)
    task_status_counts = Counter(t.status for t in tasks)
    role_counts = Counter(u.role for u in users if u.is_active)

    manual_approved = sum(
        1 for t in tasks if t.status == "Completed" and t.review_decision == "approved"
    )
    in_progress_count = sum(
        1
        for r in reports
        if r.status not in ("completed", "closed", "duplicate_confirmed", "rejected")
    )

    by_authority = []
    for so in sub_offices:
        so_reports = [r for r in reports if r.sub_office_id == so.id]
        so_tasks = [t for t in tasks if t.sub_office_id == so.id]
        by_authority.append(
            {
                "id": so.id,
                "name": so.name,
                "code": so.code,
                "total_reports": len(so_reports),
                "completed_reports": sum(
                    1 for r in so_reports if r.status in ("completed", "closed")
                ),
                "awaiting_review": sum(
                    1 for t in so_tasks if t.status == "Awaiting Local Authority Review"
                ),
                "active_tasks": sum(
                    1
                    for t in so_tasks
                    if t.status in ("Assigned", "In Progress", "Returned to Staff")
                ),
            }
        )

    return jsonify(
        {
            "totals": {
                "reports": len(reports),
                "completed": sum(1 for r in reports if r.status in ("completed", "closed")),
                "in_progress": in_progress_count,
                "awaiting_review": task_status_counts.get("Awaiting Local Authority Review", 0),
                "returned_to_staff": task_status_counts.get("Returned to Staff", 0),
                "critical_active": sum(
                    1
                    for r in reports
                    if r.priority == "CRITICAL"
                    and r.status not in ("completed", "closed", "duplicate_confirmed", "rejected")
                ),
                "manual_review_approved": manual_approved,
                "duplicates_confirmed": status_counts.get("duplicate_confirmed", 0),
                "active_users": sum(1 for u in users if u.is_active),
                "total_users": len(users),
            },
            "by_status": dict(status_counts),
            "by_priority": dict(priority_counts),
            "by_category": dict(category_counts),
            "by_task_status": dict(task_status_counts),
            "by_role": dict(role_counts),
            "by_authority": by_authority,
        }
    )


# --- Duplicate Review ---

@admin_bp.get("/duplicates")
@require_auth("admin")
def list_duplicate_candidates():
    review_status = (request.args.get("review_status") or "").strip()
    query = DuplicateCandidate.query
    if review_status:
        query = query.filter(DuplicateCandidate.review_status == review_status)
    candidates = query.order_by(DuplicateCandidate.created_at.desc()).limit(200).all()
    return jsonify({"duplicates": [dc.to_dict() for dc in candidates]})


@admin_bp.post("/duplicates/<int:candidate_id>/review")
@require_auth("admin")
def review_duplicate_candidate(candidate_id: int):
    candidate = db.session.get(DuplicateCandidate, candidate_id)
    if not candidate:
        return error_response("Duplicate candidate not found.", 404)

    data = request.get_json(silent=True) or {}
    decision = (data.get("decision") or "").strip()
    note = data.get("note")

    try:
        apply_duplicate_review(
            candidate=candidate,
            decision=decision,
            reviewer_id=g.current_user.id,
            note=note,
        )
    except ValueError as exc:
        return error_response(str(exc), 400)

    db.session.commit()
    return jsonify({"duplicate": candidate.to_dict()})


# --- Audit Logs ---

@admin_bp.post("/reports/<int:report_id>/reanalyze")
@require_auth("admin")
def admin_reanalyze_report(report_id: int):
    report = db.session.get(WasteReport, report_id)
    if not report:
        return error_response("Report not found.", 404)

    result = apply_ai_analysis(report)
    record_audit_log(
        action="REANALYZE_REPORT_AI",
        entity_type="WasteReport",
        entity_id=report.public_id,
        user_id=g.current_user.id,
        details={"ai_status": result.status, "is_placeholder": result.is_placeholder},
    )
    db.session.commit()
    return jsonify({"report": report.to_internal_dict()})


@admin_bp.get("/priority-settings")
@require_auth("admin")
def admin_get_priority_settings():
    return jsonify({"settings": get_priority_settings()})


@admin_bp.put("/priority-settings")
@require_auth("admin")
def admin_update_priority_settings():
    data = request.get_json(silent=True) or {}
    try:
        updated = save_priority_settings(data)
    except (TypeError, ValueError) as exc:
        return error_response(str(exc), 400)

    record_audit_log(
        action="UPDATE_PRIORITY_SETTINGS",
        entity_type="SystemSetting",
        entity_id="priority_thresholds",
        user_id=g.current_user.id,
        details=updated,
    )
    db.session.commit()
    return jsonify({"settings": updated})


@admin_bp.get("/audit-logs")
@require_auth("admin")
def list_audit_logs():
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(200).all()
    return jsonify({"audit_logs": [entry.to_dict() for entry in logs]})
