from flask import Blueprint, g, jsonify, request
from sqlalchemy import and_, or_
from ..auth import require_auth
from ..extensions import db
from ..models import Area, CollectionTask, User, WasteReport
from ..services.audit_service import record_audit_log
from ..services.task_service import (
    TaskServiceError,
    assign_collection_task,
    reassign_collection_task,
    review_collection_task,
)
from ..utils.validators import error_response, parse_positive_int

suboffice_bp = Blueprint("suboffice", __name__, url_prefix="/api/suboffice")


def _require_sub_office_scope():
    user = g.current_user
    if not user.sub_office_id or not user.sub_office or not user.sub_office.is_active:
        return None, error_response(
            "Your account is not linked to an active Local Authority sub-office.", 403
        )
    return user.sub_office_id, None


@suboffice_bp.get("/overview")
@require_auth("sub_office")
def get_suboffice_overview():
    """Return scoped areas, reports, staff workload, review queue, and tasks for this authority."""
    sub_office_id, err = _require_sub_office_scope()
    if err:
        return err

    areas = Area.query.filter_by(sub_office_id=sub_office_id).order_by(Area.name.asc()).all()
    area_ids = [a.id for a in areas]
    report_scope = (
        or_(
            WasteReport.sub_office_id == sub_office_id,
            and_(WasteReport.sub_office_id.is_(None), WasteReport.area_id.in_(area_ids)),
        )
        if area_ids
        else (WasteReport.sub_office_id == sub_office_id)
    )
    reports = (
        WasteReport.query.filter(report_scope)
        .order_by(WasteReport.created_at.desc())
        .limit(300)
        .all()
    )
    all_staff = (
        User.query.filter_by(role="collector", sub_office_id=sub_office_id)
        .order_by(User.is_active.desc(), User.name.asc())
        .all()
    )
    collectors = [u for u in all_staff if u.is_active]
    tasks = (
        CollectionTask.query.filter_by(sub_office_id=sub_office_id)
        .order_by(CollectionTask.assigned_at.desc())
        .limit(300)
        .all()
    )

    workload = []
    for col in collectors:
        col_tasks = [t for t in tasks if t.collector_id == col.id]
        workload.append(
            {
                **col.to_dict(),
                "workload": {
                    "assigned": sum(1 for t in col_tasks if t.status == "Assigned"),
                    "in_progress": sum(1 for t in col_tasks if t.status == "In Progress"),
                    "collected": sum(1 for t in col_tasks if t.status == "Collected"),
                    "awaiting_review": sum(
                        1 for t in col_tasks if t.status == "Awaiting Local Authority Review"
                    ),
                    "returned_to_staff": sum(
                        1 for t in col_tasks if t.status == "Returned to Staff"
                    ),
                    "completed": sum(1 for t in col_tasks if t.status == "Completed"),
                    "unable_to_collect": sum(
                        1 for t in col_tasks if t.status == "Unable to Collect"
                    ),
                    "total": len(col_tasks),
                },
            }
        )

    critical_alerts = [
        r.to_internal_dict()
        for r in reports
        if (r.priority in ("CRITICAL", "HIGH") or r.verification_status == "urgent_verification_required")
        and r.status not in ("completed", "closed", "duplicate_confirmed", "rejected")
    ]
    awaiting_review_tasks = [
        t.to_dict() for t in tasks if t.status == "Awaiting Local Authority Review"
    ]
    completed_tasks = [t.to_dict() for t in tasks if t.status == "Completed"]

    return jsonify(
        {
            "sub_office": g.current_user.sub_office.to_dict(),
            "areas": [a.to_dict() for a in areas],
            "reports": [r.to_internal_dict() for r in reports],
            "collectors": workload,
            "staff": [u.to_dict() for u in all_staff],
            "tasks": [t.to_dict() for t in tasks],
            "critical_alerts": critical_alerts,
            "awaiting_review_tasks": awaiting_review_tasks,
            "completed_tasks": completed_tasks,
            "summary": {
                "total_reports": len(reports),
                "unassigned_reports": sum(
                    1
                    for r in reports
                    if r.status in ("reported", "accepted", "under_review", "pending_verification")
                    and not r.tasks
                ),
                "critical_alerts": len(critical_alerts),
                "awaiting_review": len(awaiting_review_tasks),
                "completed_tasks": len(completed_tasks),
                "active_staff": len(collectors),
            },
        }
    )


@suboffice_bp.get("/staff")
@require_auth("sub_office")
def list_suboffice_staff():
    """List staff accounts belonging strictly to this Local Authority."""
    sub_office_id, err = _require_sub_office_scope()
    if err:
        return err
    staff = (
        User.query.filter_by(role="collector", sub_office_id=sub_office_id)
        .order_by(User.name.asc())
        .all()
    )
    return jsonify({"staff": [u.to_dict() for u in staff]})


@suboffice_bp.post("/staff")
@require_auth("sub_office")
def create_suboffice_staff():
    """Create a staff (collector) account strictly under the authenticated Local Authority."""
    sub_office_id, err = _require_sub_office_scope()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    phone = (data.get("phone") or "").strip() or None

    requested_role = (data.get("role") or "collector").strip().lower()
    if requested_role != "collector":
        return error_response(
            "Local Authorities can only create Staff (collector) accounts.", 403
        )

    requested_so_id = data.get("sub_office_id")
    if requested_so_id is not None and str(requested_so_id).strip() != "":
        try:
            parsed_so_id = parse_positive_int(requested_so_id, "sub_office_id")
        except ValueError as exc:
            return error_response(str(exc), 400)
        if parsed_so_id != sub_office_id:
            return error_response(
                "You can only create staff accounts under your own Local Authority.", 403
            )

    if not name or not email or not password:
        return error_response("Name, email, and password are required.", 400)
    if len(password) < 8:
        return error_response("Password must be at least 8 characters long.", 400)
    if User.query.filter_by(email=email).first():
        return error_response("An account with this email already exists.", 409)

    staff = User(
        name=name,
        email=email,
        role="collector",
        is_super_admin=False,
        phone=phone,
        sub_office_id=sub_office_id,
        created_by_id=g.current_user.id,
    )
    staff.set_password(password)
    db.session.add(staff)
    db.session.flush()

    record_audit_log(
        action="CREATE_STAFF",
        entity_type="User",
        entity_id=staff.id,
        user_id=g.current_user.id,
        details={
            "email": staff.email,
            "role": "collector",
            "sub_office_id": sub_office_id,
            "created_by_role": "sub_office",
        },
    )
    db.session.commit()
    return jsonify({"staff": staff.to_dict()}), 201


@suboffice_bp.patch("/staff/<int:staff_id>")
@require_auth("sub_office")
def update_suboffice_staff(staff_id: int):
    """Update or activate/deactivate a staff account belonging to this Local Authority."""
    sub_office_id, err = _require_sub_office_scope()
    if err:
        return err

    staff = db.session.get(User, staff_id)
    if not staff:
        return error_response("Staff account not found.", 404)

    if staff.role != "collector" or staff.sub_office_id != sub_office_id:
        return error_response(
            "You can only manage staff accounts under your own Local Authority.", 403
        )

    data = request.get_json(silent=True) or {}
    if "role" in data and data["role"] != "collector":
        return error_response("Local Authorities cannot change a staff member's role.", 403)
    if "sub_office_id" in data and data["sub_office_id"] is not None:
        try:
            parsed_so_id = parse_positive_int(data["sub_office_id"], "sub_office_id")
        except ValueError as exc:
            return error_response(str(exc), 400)
        if parsed_so_id != sub_office_id:
            return error_response(
                "Local Authorities cannot transfer staff to another authority.", 403
            )

    if "name" in data and (data["name"] or "").strip():
        staff.name = data["name"].strip()
    if "phone" in data:
        staff.phone = (data["phone"] or "").strip() or None
    if "is_active" in data:
        staff.is_active = bool(data["is_active"])
    if data.get("password"):
        if len(data["password"]) < 8:
            return error_response("Password must be at least 8 characters long.", 400)
        staff.set_password(data["password"])

    record_audit_log(
        action="UPDATE_STAFF",
        entity_type="User",
        entity_id=staff.id,
        user_id=g.current_user.id,
        details={"is_active": staff.is_active, "sub_office_id": sub_office_id},
    )
    db.session.commit()
    return jsonify({"staff": staff.to_dict()})


@suboffice_bp.post("/tasks")
@require_auth("sub_office")
def create_task_for_report():
    """Assign a collection task for a report within this Local Authority."""
    sub_office_id, err = _require_sub_office_scope()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    try:
        report_id = parse_positive_int(data.get("report_id"), "report_id")
        collector_id = parse_positive_int(data.get("collector_id"), "collector_id")
    except ValueError as exc:
        return error_response(str(exc), 400)

    report = db.session.get(WasteReport, report_id)
    if not report:
        return error_response("Report not found.", 404)

    collector = db.session.get(User, collector_id)
    if not collector:
        return error_response("Staff member not found.", 404)

    try:
        task = assign_collection_task(
            report=report,
            collector=collector,
            assigned_by=g.current_user,
            assignment_notes=data.get("assignment_notes"),
            enforced_sub_office_id=sub_office_id,
        )
    except TaskServiceError as exc:
        return error_response(str(exc), exc.status_code)

    db.session.commit()
    return jsonify({"task": task.to_dict()}), 201


@suboffice_bp.patch("/tasks/<int:task_id>/reassign")
@require_auth("sub_office")
def reassign_task(task_id: int):
    """Reassign an existing task to another staff member in the same Local Authority."""
    sub_office_id, err = _require_sub_office_scope()
    if err:
        return err

    task = db.session.get(CollectionTask, task_id)
    if not task:
        return error_response("Task not found.", 404)

    data = request.get_json(silent=True) or {}
    try:
        collector_id = parse_positive_int(data.get("collector_id"), "collector_id")
    except ValueError as exc:
        return error_response(str(exc), 400)

    new_collector = db.session.get(User, collector_id)
    if not new_collector:
        return error_response("Staff member not found.", 404)

    try:
        updated = reassign_collection_task(
            task=task,
            new_collector=new_collector,
            actor=g.current_user,
            assignment_notes=data.get("assignment_notes"),
            enforced_sub_office_id=sub_office_id,
        )
    except TaskServiceError as exc:
        return error_response(str(exc), exc.status_code)

    db.session.commit()
    return jsonify({"task": updated.to_dict()})


@suboffice_bp.get("/tasks/<int:task_id>")
@require_auth("sub_office")
def get_suboffice_task_detail(task_id: int):
    """Return full details for a task belonging strictly to this Local Authority."""
    sub_office_id, err = _require_sub_office_scope()
    if err:
        return err
    task = db.session.get(CollectionTask, task_id)
    if not task:
        return error_response("Task not found.", 404)
    if task.sub_office_id != sub_office_id:
        return error_response("You cannot access tasks belonging to another Local Authority.", 403)
    return jsonify({"task": task.to_dict()})


@suboffice_bp.post("/tasks/<int:task_id>/review")
@require_auth("sub_office")
def manual_review_task(task_id: int):
    """Approve completion or return a task to staff with required instructions."""
    sub_office_id, err = _require_sub_office_scope()
    if err:
        return err

    task = db.session.get(CollectionTask, task_id)
    if not task:
        return error_response("Task not found.", 404)

    data = request.get_json(silent=True) or {}
    decision = data.get("decision")
    reason = data.get("reason")

    try:
        updated = review_collection_task(
            task=task,
            reviewer=g.current_user,
            decision=decision,
            reason=reason,
            enforced_sub_office_id=sub_office_id,
        )
    except TaskServiceError as exc:
        return error_response(str(exc), exc.status_code)

    db.session.commit()
    return jsonify({"task": updated.to_dict()})
