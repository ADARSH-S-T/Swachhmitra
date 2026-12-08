from collections import defaultdict
from datetime import datetime, timedelta, timezone
from flask import Blueprint, g, jsonify, request
from ..auth import require_auth
from ..models import WasteReport, ensure_utc
from ..utils.rate_limiter import rate_limit
from ..utils.validators import error_response
from .public_routes import _parse_tz_offset_minutes, handle_report_submission

citizen_bp = Blueprint("citizen", __name__, url_prefix="/api/citizen")

EXCLUDED_CONTRIBUTION_STATUSES = ("rejected", "duplicate_confirmed")
COMPLETED_STATUSES = ("completed", "closed")


def _is_successful_report(report: WasteReport) -> bool:
    return (
        report.status not in EXCLUDED_CONTRIBUTION_STATUSES
        and report.review_state != "duplicate_confirmed"
    )


def _is_verified_report(report: WasteReport) -> bool:
    return _is_successful_report(report) and (
        report.verification_status == "verified" or report.status in COMPLETED_STATUSES
    )


def _is_completed_report(report: WasteReport) -> bool:
    return _is_successful_report(report) and report.status in COMPLETED_STATUSES


@citizen_bp.post("/reports")
@require_auth("citizen")
@rate_limit("citizen_submit", max_requests=25, window_seconds=60)
def submit_citizen_report():
    """Submit a waste report owned by the authenticated citizen."""
    return handle_report_submission(citizen_id=g.current_user.id, actor_user=g.current_user)


@citizen_bp.get("/reports")
@require_auth("citizen")
def list_my_reports():
    """Return only waste reports owned by the authenticated citizen."""
    reports = (
        WasteReport.query.filter_by(citizen_id=g.current_user.id)
        .order_by(WasteReport.created_at.desc())
        .limit(300)
        .all()
    )
    return jsonify(
        {
            "reports": [
                r.to_public_dict(include_completion_photo=True, include_timeline=True)
                for r in reports
            ]
        }
    )


@citizen_bp.get("/reports/<string:public_id>")
@require_auth("citizen")
def get_my_report_detail(public_id: str):
    """Track a specific report owned by the authenticated citizen."""
    normalized_id = (public_id or "").strip().upper()
    if not normalized_id:
        return error_response("Report ID is required.", 400)

    report = WasteReport.query.filter_by(public_id=normalized_id).first()
    if not report:
        return error_response(f"No report found with ID '{normalized_id}'.", 404)

    if report.citizen_id != g.current_user.id:
        return error_response("You are only authorized to view your own reports.", 403)

    return jsonify(
        {
            "report": report.to_public_dict(
                include_completion_photo=True, include_timeline=True
            )
        }
    )


@citizen_bp.get("/contributions")
@require_auth("citizen")
def get_my_contributions():
    """Return citizen contribution statistics clearly separating accepted, verified, and completed."""
    try:
        tz_offset_minutes = _parse_tz_offset_minutes(request.args.get("tz_offset_minutes"))
    except ValueError as exc:
        return error_response(str(exc), 400)

    reports = (
        WasteReport.query.filter_by(citizen_id=g.current_user.id)
        .order_by(WasteReport.created_at.desc())
        .all()
    )

    accepted_reports = [r for r in reports if _is_successful_report(r)]
    verified_reports = [r for r in reports if _is_verified_report(r)]
    completed_reports = [r for r in reports if _is_completed_report(r)]
    excluded_reports = [r for r in reports if not _is_successful_report(r)]

    # Shift UTC instants to viewer's local wall clock (UTC - tz_offset_minutes) for month bucketing
    tz_delta = timedelta(minutes=tz_offset_minutes)
    now_local = datetime.now(timezone.utc) - tz_delta
    current_month_key = now_local.strftime("%Y-%m")
    monthly_buckets = defaultdict(
        lambda: {"accepted": 0, "verified": 0, "completed": 0, "excluded": 0}
    )

    for rep in reports:
        rep_utc = ensure_utc(rep.created_at)
        month_key = (rep_utc - tz_delta).strftime("%Y-%m") if rep_utc else current_month_key
        if not _is_successful_report(rep):
            monthly_buckets[month_key]["excluded"] += 1
            continue
        monthly_buckets[month_key]["accepted"] += 1
        if _is_verified_report(rep):
            monthly_buckets[month_key]["verified"] += 1
        if _is_completed_report(rep):
            monthly_buckets[month_key]["completed"] += 1

    this_month = dict(
        monthly_buckets.get(
            current_month_key,
            {"accepted": 0, "verified": 0, "completed": 0, "excluded": 0},
        )
    )
    monthly_goal = 5
    encouragement = (
        "Great work! You reached this month's 5-report civic goal."
        if this_month["accepted"] >= monthly_goal
        else (
            f"You have {this_month['accepted']} valid report(s) this month — "
            f"{monthly_goal - this_month['accepted']} more to hit your monthly community goal!"
        )
    )

    monthly_history = [
        {"month": m, **vals} for m, vals in sorted(monthly_buckets.items(), reverse=True)
    ]

    return jsonify(
        {
            "summary": {
                "accepted_reports": len(accepted_reports),
                "verified_reports": len(verified_reports),
                "completed_reports": len(completed_reports),
                "excluded_reports": len(excluded_reports),
                "in_progress_reports": len(accepted_reports) - len(completed_reports),
            },
            "current_month": {
                "month": current_month_key,
                "goal": monthly_goal,
                "encouragement": encouragement,
                **this_month,
            },
            "monthly_history": monthly_history,
            "reports": [
                r.to_public_dict(include_completion_photo=True, include_timeline=True)
                for r in reports
            ],
        }
    )
