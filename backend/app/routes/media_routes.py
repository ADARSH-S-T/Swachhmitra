from flask import Blueprint, send_file
from ..auth import authenticate_request_user
from ..extensions import db
from ..models import CollectionTask, TaskPhotoAttempt, WasteReport
from ..services.storage_service import resolve_safe_upload_path
from ..utils.validators import error_response

media_bp = Blueprint("media", __name__, url_prefix="/api/media")


@media_bp.get("/<path:rel_path>")
def serve_protected_media(rel_path: str):
    """Serve uploaded photos safely after verifying viewer authorization."""
    user, err = authenticate_request_user(allow_query_token=True)
    if err is not None:
        return err

    normalized = (rel_path or "").replace("\\", "/").lstrip("/")
    safe_path = resolve_safe_upload_path(normalized)
    if safe_path is None:
        return error_response("Media file not found.", 404)

    if normalized.startswith("completions/"):
        attempt = TaskPhotoAttempt.query.filter_by(photo_path=normalized).first()
        task = (
            db.session.get(CollectionTask, attempt.task_id)
            if attempt
            else CollectionTask.query.filter_by(completion_photo_path=normalized).first()
        )
        if not task:
            return error_response("Associated task record not found.", 404)
        report = db.session.get(WasteReport, task.report_id)

        allowed = False
        if user.role == "admin":
            allowed = True
        elif user.role == "sub_office" and user.sub_office_id == task.sub_office_id:
            allowed = True
        elif user.role == "collector" and user.id == task.collector_id:
            allowed = True
        elif user.role == "citizen" and report and report.citizen_id == user.id:
            allowed = True

        if not allowed:
            return error_response("You are not authorized to view this verification photo.", 403)

    return send_file(safe_path)
