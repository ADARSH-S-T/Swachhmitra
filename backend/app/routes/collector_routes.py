from flask import Blueprint, g, jsonify, request
from ..auth import require_auth
from ..extensions import db
from ..models import CollectionTask
from ..services.task_service import (
    TaskServiceError,
    submit_collection_photo_for_review,
    update_collector_task_status,
)
from ..utils.validators import error_response

collector_bp = Blueprint("collector", __name__, url_prefix="/api/collector")


@collector_bp.get("/tasks")
@require_auth("collector")
def list_my_tasks():
    """Return tasks assigned only to the authenticated staff member within their authority."""
    collector = g.current_user
    query = CollectionTask.query.filter(CollectionTask.collector_id == collector.id)
    if collector.sub_office_id is not None:
        query = query.filter(CollectionTask.sub_office_id == collector.sub_office_id)

    status_filter = (request.args.get("status") or "").strip()
    if status_filter:
        if status_filter not in CollectionTask.VALID_STATUSES:
            return error_response(f"Invalid status filter '{status_filter}'.", 400)
        query = query.filter(CollectionTask.status == status_filter)

    tasks = query.order_by(CollectionTask.assigned_at.desc()).all()
    return jsonify({"tasks": [t.to_dict() for t in tasks]})


@collector_bp.get("/tasks/<int:task_id>")
@require_auth("collector")
def get_my_task_detail(task_id: int):
    """Return full detail for a single task assigned to the authenticated staff member."""
    collector = g.current_user
    task = db.session.get(CollectionTask, task_id)
    if not task:
        return error_response("Task not found.", 404)
    if task.collector_id != collector.id or (
        collector.sub_office_id is not None and task.sub_office_id != collector.sub_office_id
    ):
        return error_response("You are not authorized to access this task.", 403)
    return jsonify({"task": task.to_dict()})


@collector_bp.post("/tasks/<int:task_id>/collect")
@require_auth("collector")
def submit_collection_evidence(task_id: int):
    """Submit a required collection photo for an assigned task and route to Local Authority review."""
    task = db.session.get(CollectionTask, task_id)
    if not task:
        return error_response("Task not found.", 404)

    photo_file = request.files.get("photo")
    completion_note = request.form.get("completion_note")
    client_captured_at = request.form.get("client_captured_at")

    try:
        updated_task, attempt = submit_collection_photo_for_review(
            task=task,
            collector=g.current_user,
            photo_file=photo_file,
            completion_note=completion_note,
            client_captured_at=client_captured_at,
        )
    except TaskServiceError as exc:
        return error_response(str(exc), exc.status_code)

    return jsonify(
        {
            "task": updated_task.to_dict(),
            "attempt": attempt.to_dict(),
        }
    )


@collector_bp.patch("/tasks/<int:task_id>/status")
@require_auth("collector")
def update_my_task_status(task_id: int):
    """Update status ('In Progress' or 'Collected' with required photo) for an assigned task."""
    task = db.session.get(CollectionTask, task_id)
    if not task:
        return error_response("Task not found.", 404)

    if request.content_type and "multipart/form-data" in request.content_type:
        new_status = (request.form.get("status") or "").strip()
        completion_note = request.form.get("completion_note")
        photo_file = request.files.get("photo")
        client_captured_at = request.form.get("client_captured_at")
    else:
        data = request.get_json(silent=True) or {}
        new_status = (data.get("status") or "").strip()
        completion_note = data.get("completion_note")
        photo_file = None
        client_captured_at = data.get("client_captured_at")

    if not new_status:
        return error_response("A new status is required.", 400)

    try:
        updated = update_collector_task_status(
            task=task,
            collector=g.current_user,
            new_status=new_status,
            completion_note=completion_note,
            photo_file=photo_file,
            client_captured_at=client_captured_at,
        )
    except TaskServiceError as exc:
        return error_response(str(exc), exc.status_code)

    db.session.commit()
    return jsonify({"task": updated.to_dict()})
