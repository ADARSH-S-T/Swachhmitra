from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import threading
from flask import Blueprint, current_app, jsonify, request, send_file
from sqlalchemy import or_
from ..auth import get_optional_authenticated_user
from ..extensions import db
from ..models import Area, SubOffice, WasteReport
from ..services.ai_service import (
    AIAnalysisResult,
    analyze_image_path_for_validation,
    apply_ai_analysis,
)
from ..services.audit_service import record_audit_log
from ..services.duplicate_service import (
    detect_duplicate_candidates,
    evaluate_duplicate_status,
)
from ..services.geo_service import match_area_for_coordinates, validate_coordinates
from ..services.storage_service import (
    FileValidationError,
    resolve_safe_upload_path,
    save_validated_image_bytes,
    validate_image_upload,
)
from ..services.task_service import record_status_history
from ..utils.rate_limiter import rate_limit
from ..utils.validators import error_response, parse_optional_client_timestamp

public_bp = Blueprint("public", __name__, url_prefix="/api/public")

MAX_DESCRIPTION_LENGTH = 2000
_SUBMISSION_TX_LOCK = threading.Lock()


def _parse_iso_date(raw_value: str, field_name: str, tz_offset_minutes: int = 0) -> datetime:
    try:
        parsed = datetime.strptime(raw_value.strip(), "%Y-%m-%d")
        return parsed.replace(tzinfo=timezone.utc) + timedelta(minutes=tz_offset_minutes)
    except ValueError:
        raise ValueError(f"Invalid {field_name}. Expected YYYY-MM-DD format.")


def _parse_tz_offset_minutes(raw_value) -> int:
    """Parse JS Date.getTimezoneOffset() minutes (clamped to [-840, 840], UTC=0 default)."""
    if raw_value is None or str(raw_value).strip() == "":
        return 0
    try:
        offset = int(str(raw_value).strip())
    except ValueError:
        raise ValueError("Invalid tz_offset_minutes filter.")
    if not (-840 <= offset <= 840):
        raise ValueError("tz_offset_minutes must be between -840 and 840.")
    return offset


def _parse_location_metadata(form) -> tuple[str, float | None, str | None]:
    raw_source = (form.get("location_source") or "gps").strip().lower()
    if raw_source not in WasteReport.VALID_LOCATION_SOURCES:
        raise ValueError(
            "Invalid location_source. Must be 'gps', 'manual_map', 'manual_address', or 'manual_coordinates'."
        )

    raw_acc = (form.get("gps_accuracy_meters") or "").strip()
    accuracy = None
    if raw_acc:
        try:
            accuracy = float(raw_acc)
        except ValueError:
            raise ValueError("gps_accuracy_meters must be numeric.")
        if accuracy < 0 or accuracy > 100000:
            raise ValueError("gps_accuracy_meters must be between 0 and 100000.")
        accuracy = round(accuracy, 1)

    manual_address = (form.get("manual_address") or "").strip() or None
    if manual_address and len(manual_address) > 255:
        manual_address = manual_address[:255]

    return raw_source, accuracy, manual_address


def _run_validation_pipeline(photo_file, latitude: float, longitude: float) -> tuple[dict, dict, AIAnalysisResult]:
    """Validate image, run AI screening on a temporary file, and evaluate duplicates."""
    validated_img = validate_image_upload(photo_file)

    with tempfile.TemporaryDirectory(prefix="evsel_val_") as tmp_dir:
        tmp_path = Path(tmp_dir) / f"upload.{validated_img['ext']}"
        tmp_path.write_bytes(validated_img["raw_bytes"])
        ai_result = analyze_image_path_for_validation(tmp_path)

    dup_eval = evaluate_duplicate_status(
        image_sha256=validated_img["image_sha256"],
        image_phash=validated_img["image_phash"],
        image_embedding=validated_img["image_embedding"],
        latitude=latitude,
        longitude=longitude,
    )

    eligibility = ai_result.eligibility_status
    explanation = ai_result.explanation or ""
    if dup_eval["is_duplicate"]:
        if not dup_eval["allow_override"]:
            eligibility = "rejected"
        explanation = f"{explanation} {dup_eval['message']}".strip()

    matched_area = match_area_for_coordinates(latitude, longitude)
    has_configured_areas = Area.query.count() > 0
    service_area_info = {
        "matched": bool(matched_area),
        "status": (
            "matched"
            if matched_area
            else ("outside_configured_areas" if has_configured_areas else "no_areas_configured")
        ),
        "area_id": matched_area.id if matched_area else None,
        "area_name": matched_area.name if matched_area else None,
        "sub_office_name": (
            matched_area.sub_office.name if matched_area and matched_area.sub_office else None
        ),
        "message": (
            f"Matched service area: {matched_area.name}"
            if matched_area
            else "Coordinates are outside currently defined service areas (will require admin routing)."
        ),
    }

    validation_payload = {
        "eligibility_status": eligibility,
        "verification_status": ai_result.verification_status,
        "priority": ai_result.priority,
        "location_validation_status": ai_result.location_validation_status,
        "service_area": service_area_info,
        "explanation": explanation,
        "ai_analysis": {
            "status": ai_result.status,
            "is_placeholder": ai_result.is_placeholder,
            "model_name": ai_result.model_name,
            "model_version": ai_result.model_version,
            "dataset_version": ai_result.dataset_version,
            "category": ai_result.category,
            "fill_level": ai_result.fill_level,
            "confidence": ai_result.confidence,
            "severity": ai_result.severity,
            "hazard_classification": ai_result.hazard_classification,
            "living_being_status": ai_result.living_being_status,
            "headline": ai_result.category or ai_result.status,
            "summary": ai_result.summary,
            "error": ai_result.error,
        },
        "duplicate": {
            "is_duplicate": dup_eval["is_duplicate"],
            "duplicate_status": dup_eval["duplicate_status"],
            "allow_override": dup_eval["allow_override"],
            "message": dup_eval["message"],
            "distance_meters": dup_eval["distance_meters"],
            "image_similarity": dup_eval["image_similarity"],
            "nearby_distinct_count": dup_eval["nearby_distinct_count"],
            "existing_report": dup_eval["existing_report"],
        },
    }
    return validation_payload, validated_img, ai_result


@public_bp.get("/stats")
def get_public_stats():
    """Return real database aggregate totals for the public portal without exposing PII."""
    excluded_statuses = ("rejected", "duplicate_confirmed")
    resolved_statuses = ("completed", "closed")
    in_progress_statuses = (
        "reported",
        "accepted",
        "under_review",
        "pending_verification",
        "assigned",
        "in_progress",
        "collected",
        "awaiting_review",
        "returned_to_staff",
        "unable_to_collect",
    )

    total_submitted = WasteReport.query.count()
    total_reports = WasteReport.query.filter(WasteReport.status.notin_(excluded_statuses)).count()
    resolved_reports = WasteReport.query.filter(WasteReport.status.in_(resolved_statuses)).count()
    in_progress_reports = WasteReport.query.filter(
        WasteReport.status.in_(in_progress_statuses)
    ).count()
    pending_review_reports = WasteReport.query.filter(
        WasteReport.status.in_(("collected", "awaiting_review"))
    ).count()
    service_areas = Area.query.count()
    local_authorities = SubOffice.query.filter_by(is_active=True).count()

    return jsonify(
        {
            "total_reports": total_reports,
            "total_submitted": total_submitted,
            "in_progress_reports": in_progress_reports,
            "resolved_reports": resolved_reports,
            "pending_review_reports": pending_review_reports,
            "service_areas": service_areas,
            "local_authorities": local_authorities,
        }
    )


@public_bp.get("/filters")
def get_public_filter_options():
    """Return public-safe filter metadata (areas, sub-office names, valid statuses)."""
    areas = Area.query.order_by(Area.name.asc()).all()
    sub_offices = SubOffice.query.filter_by(is_active=True).order_by(SubOffice.name.asc()).all()
    return jsonify(
        {
            "statuses": list(WasteReport.VALID_STATUSES),
            "priorities": list(WasteReport.VALID_PRIORITIES),
            "areas": [
                {
                    "id": a.id,
                    "name": a.name,
                    "sub_office_id": a.sub_office_id,
                    "boundary_type": a.boundary_type,
                    "center_lat": a.center_lat,
                    "center_lng": a.center_lng,
                    "radius_meters": a.radius_meters,
                }
                for a in areas
            ],
            "sub_offices": [
                {"id": so.id, "name": so.name, "code": so.code} for so in sub_offices
            ],
        }
    )


@public_bp.get("/reports")
def list_public_reports():
    """List waste reports for the public map and dashboard with optional filters."""
    query = WasteReport.query

    status = (request.args.get("status") or "").strip()
    if status:
        if status not in WasteReport.VALID_STATUSES:
            return error_response(f"Invalid status filter '{status}'.", 400)
        query = query.filter(WasteReport.status == status)

    area_id = (request.args.get("area_id") or "").strip()
    if area_id:
        try:
            query = query.filter(WasteReport.area_id == int(area_id))
        except ValueError:
            return error_response("Invalid area_id filter.", 400)

    sub_office_id = (request.args.get("sub_office_id") or "").strip()
    if sub_office_id:
        try:
            query = query.filter(WasteReport.sub_office_id == int(sub_office_id))
        except ValueError:
            return error_response("Invalid sub_office_id filter.", 400)

    try:
        tz_offset = _parse_tz_offset_minutes(request.args.get("tz_offset_minutes"))
    except ValueError as exc:
        return error_response(str(exc), 400)

    date_from = (request.args.get("date_from") or "").strip()
    if date_from:
        try:
            dt_from = _parse_iso_date(date_from, "date_from", tz_offset)
        except ValueError as exc:
            return error_response(str(exc), 400)
        query = query.filter(WasteReport.created_at >= dt_from)

    date_to = (request.args.get("date_to") or "").strip()
    if date_to:
        try:
            dt_to = _parse_iso_date(date_to, "date_to", tz_offset) + timedelta(days=1)
        except ValueError as exc:
            return error_response(str(exc), 400)
        query = query.filter(WasteReport.created_at < dt_to)

    search = (request.args.get("search") or "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(WasteReport.public_id.ilike(pattern), WasteReport.description.ilike(pattern))
        )

    reports = query.order_by(WasteReport.created_at.desc()).limit(500).all()
    return jsonify({"reports": [r.to_public_dict() for r in reports], "count": len(reports)})


@public_bp.post("/reports/validate")
@rate_limit("public_validate", max_requests=40, window_seconds=60)
def validate_public_report():
    """Run pre-submission AI classification, living-being, location, and duplicate validation."""
    if "video" in request.files and request.files["video"].filename:
        return error_response(
            "Video uploads are planned for a later phase and are not supported yet.", 400
        )

    photo_file = request.files.get("photo")
    if photo_file is None:
        return error_response("A waste/bin photo ('photo') is required.", 400)

    try:
        latitude, longitude = validate_coordinates(
            request.form.get("latitude"), request.form.get("longitude")
        )
        location_source, gps_accuracy_meters, manual_address = _parse_location_metadata(
            request.form
        )
    except ValueError as exc:
        return error_response(str(exc), 400)

    try:
        validation_payload, _validated_img, _ai_result = _run_validation_pipeline(
            photo_file, latitude, longitude
        )
    except FileValidationError as exc:
        return error_response(str(exc), 400)

    validation_payload["location"] = {
        "latitude": latitude,
        "longitude": longitude,
        "location_source": location_source,
        "gps_accuracy_meters": gps_accuracy_meters,
        "manual_address": manual_address,
    }
    return jsonify(validation_payload), 200


@public_bp.post("/reports")
@rate_limit("public_submit", max_requests=20, window_seconds=60)
def submit_public_report():
    """Accept a validated waste report, enforcing backend AI, privacy, and duplicate rules."""
    optional_user = get_optional_authenticated_user()
    citizen_id = optional_user.id if optional_user and optional_user.role == "citizen" else None
    return handle_report_submission(citizen_id=citizen_id, actor_user=optional_user)


def handle_report_submission(citizen_id: int | None = None, actor_user=None):
    """Shared validated report submission logic for public and citizen endpoints."""
    if "video" in request.files and request.files["video"].filename:
        return error_response(
            "Video uploads are planned for a later phase and are not supported yet. Please upload a photo instead.",
            400,
        )

    photo_file = request.files.get("photo")
    if photo_file is None:
        return error_response("A waste/bin photo ('photo') is required.", 400)

    try:
        latitude, longitude = validate_coordinates(
            request.form.get("latitude"), request.form.get("longitude")
        )
        location_source, gps_accuracy_meters, manual_address = _parse_location_metadata(
            request.form
        )
    except ValueError as exc:
        return error_response(str(exc), 400)

    client_captured_at = parse_optional_client_timestamp(request.form.get("client_captured_at"))

    description = (request.form.get("description") or "").strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        return error_response(
            f"Description must be {MAX_DESCRIPTION_LENGTH} characters or fewer.", 400
        )

    confirm_different_issue = (
        (request.form.get("confirm_different_issue") or "").strip().lower()
        in ("1", "true", "yes", "on")
    )
    require_ai_verified = (
        (request.form.get("require_ai_verified") or "").strip().lower()
        in ("1", "true", "yes", "on")
    )

    try:
        validation_payload, validated_img, ai_result = _run_validation_pipeline(
            photo_file, latitude, longitude
        )
    except FileValidationError as exc:
        return error_response(str(exc), 400)

    # Reject living-being primary subject, private indoor household waste, or no-waste photos
    # BEFORE saving image to permanent storage
    if ai_result.status == "completed" and ai_result.eligibility_status == "rejected":
        return (
            jsonify(
                {
                    "error": ai_result.explanation or "Report rejected during image validation.",
                    "validation": validation_payload,
                }
            ),
            422,
        )

    if require_ai_verified and ai_result.status in ("unavailable", "failed"):
        return (
            jsonify(
                {
                    "error": "AI model unavailable. Report analysis cannot be completed.",
                    "validation": validation_payload,
                }
            ),
            503,
        )

    # Serialize duplicate check + insert cleanly to prevent concurrent race conditions
    with _SUBMISSION_TX_LOCK:
        dup_eval = evaluate_duplicate_status(
            image_sha256=validated_img["image_sha256"],
            image_phash=validated_img["image_phash"],
            image_embedding=validated_img["image_embedding"],
            latitude=latitude,
            longitude=longitude,
        )

        if dup_eval["is_duplicate"] and (not dup_eval["allow_override"] or not confirm_different_issue):
            existing_rep = dup_eval.get("existing_report") or {}
            record_audit_log(
                action="DUPLICATE_ATTEMPT_BLOCKED",
                entity_type="WasteReport",
                entity_id=existing_rep.get("public_id", "UNKNOWN"),
                user_id=citizen_id,
                details={
                    "duplicate_status": dup_eval["duplicate_status"],
                    "distance_meters": dup_eval["distance_meters"],
                    "image_similarity": dup_eval["image_similarity"],
                },
            )
            db.session.commit()
            validation_payload["duplicate"] = {
                k: dup_eval[k]
                for k in (
                    "is_duplicate",
                    "duplicate_status",
                    "allow_override",
                    "message",
                    "distance_meters",
                    "image_similarity",
                    "nearby_distinct_count",
                    "existing_report",
                )
            }
            return (
                jsonify(
                    {
                        "error": dup_eval["message"],
                        "existing_report": dup_eval["existing_report"],
                        "validation": validation_payload,
                    }
                ),
                409,
            )

        image_rel_path = save_validated_image_bytes(
            validated_img["raw_bytes"], validated_img["ext"], subfolder="reports"
        )
        matched_area = match_area_for_coordinates(latitude, longitude)

        initial_status = (
            "pending_verification"
            if ai_result.status == "completed" and ai_result.eligibility_status == "pending_verification"
            else "reported"
        )

        dup_status = (
            "nearby_distinct_confirmed"
            if dup_eval["is_duplicate"] and confirm_different_issue
            else dup_eval["duplicate_status"]
        )
        existing_ref = (dup_eval.get("existing_report") or {}).get("public_id")

        report = WasteReport(
            citizen_id=citizen_id,
            media_type="image",
            image_path=image_rel_path,
            image_sha256=validated_img["image_sha256"],
            image_phash=validated_img["image_phash"],
            image_embedding=json.dumps(validated_img["image_embedding"]),
            latitude=latitude,
            longitude=longitude,
            location_source=location_source,
            gps_accuracy_meters=gps_accuracy_meters,
            manual_address=manual_address,
            client_captured_at=client_captured_at,
            description=description or None,
            area_id=matched_area.id if matched_area else None,
            sub_office_id=matched_area.sub_office_id if matched_area else None,
            status=initial_status,
            review_state="pending",
            duplicate_status=dup_status,
            duplicate_of_report_id=existing_ref,
        )
        apply_ai_analysis(report, precomputed_result=ai_result)
        db.session.add(report)
        db.session.flush()

        candidates = detect_duplicate_candidates(report, duplicate_eval=dup_eval)

        record_status_history(
            report_id=report.id,
            task_id=None,
            event_type="REPORT_ACCEPTED",
            from_status=None,
            to_status=initial_status,
            public_summary=(
                "Report accepted and queued for verification."
                if initial_status == "pending_verification"
                else "Report accepted and ready for Local Authority assignment."
            ),
            actor=actor_user,
        )

        record_audit_log(
            action="REPORT_SUBMITTED",
            entity_type="WasteReport",
            entity_id=report.public_id,
            user_id=citizen_id,
            details={
                "area_id": report.area_id,
                "sub_office_id": report.sub_office_id,
                "priority": report.priority,
                "ai_status": report.ai_status,
                "duplicate_status": report.duplicate_status,
                "duplicate_candidates_found": len(candidates),
            },
        )
        db.session.commit()
    current_app.logger.info(
        "Waste report submitted: %s (priority=%s, ai_status=%s, duplicate_status=%s)",
        report.public_id,
        report.priority,
        report.ai_status,
        report.duplicate_status,
    )

    return (
        jsonify(
            {
                "message": "Waste report submitted successfully.",
                "report": report.to_public_dict(
                    include_completion_photo=bool(citizen_id), include_timeline=True
                ),
                "duplicate_flagged": len(candidates) > 0,
            }
        ),
        201,
    )


@public_bp.get("/reports/<string:public_id>")
def get_public_report_status(public_id: str):
    """Retrieve public status and summary for a submitted report by its public tracking ID."""
    normalized_id = (public_id or "").strip().upper()
    if not normalized_id:
        return error_response("Report ID is required.", 400)

    report = WasteReport.query.filter_by(public_id=normalized_id).first()
    if not report:
        return error_response(f"No report found with ID '{normalized_id}'.", 404)

    viewer = get_optional_authenticated_user()
    can_view_completion_photo = False
    if viewer:
        if viewer.role == "admin":
            can_view_completion_photo = True
        elif viewer.role == "sub_office" and viewer.sub_office_id == report.sub_office_id:
            can_view_completion_photo = True
        elif viewer.role == "citizen" and report.citizen_id == viewer.id:
            can_view_completion_photo = True
        elif viewer.role == "collector" and any(
            t.collector_id == viewer.id for t in (report.tasks or [])
        ):
            can_view_completion_photo = True

    return jsonify(
        {
            "report": report.to_public_dict(
                include_completion_photo=can_view_completion_photo, include_timeline=True
            )
        }
    )


@public_bp.get("/media/<path:rel_path>")
def serve_public_media(rel_path: str):
    """Safely serve public report media files; completion photos require authorized viewer access."""
    normalized = (rel_path or "").replace("\\", "/").lstrip("/")
    if normalized.startswith("completions/"):
        return error_response(
            "Completion verification photos require authorized viewer authentication.", 403
        )
    safe_path = resolve_safe_upload_path(rel_path)
    if safe_path is None:
        return error_response("Media file not found.", 404)
    return send_file(safe_path)
