import json
import uuid
from datetime import datetime, timezone
from sqlalchemy import TypeDecorator
from werkzeug.security import check_password_hash, generate_password_hash
from .extensions import db


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalize a naive (SQLite) or aware datetime to UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_utc_iso(dt: datetime | None) -> str | None:
    """Serialize a datetime consistently as an explicit UTC ISO-8601 string with 'Z'."""
    normalized = ensure_utc(dt)
    if normalized is None:
        return None
    return normalized.isoformat().replace("+00:00", "Z")


class UTCDateTime(TypeDecorator):
    """Store and retrieve UTC datetimes consistently even on SQLite (which drops tzinfo)."""

    impl = db.DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return ensure_utc(parsed)
        return ensure_utc(value)

    def process_result_value(self, value, dialect):
        return ensure_utc(value)


def generate_public_report_id() -> str:
    """Generate a readable unique public tracking ID for waste reports."""
    return f"WR-{uuid.uuid4().hex[:8].upper()}"


class SubOffice(db.Model):
    __tablename__ = "sub_offices"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    code = db.Column(db.String(40), nullable=False, unique=True)
    contact_email = db.Column(db.String(150), nullable=True)
    contact_phone = db.Column(db.String(40), nullable=True)
    address = db.Column(db.String(255), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(UTCDateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    users = db.relationship("User", back_populates="sub_office", lazy="select")
    areas = db.relationship("Area", back_populates="sub_office", lazy="select")
    reports = db.relationship("WasteReport", back_populates="sub_office", lazy="select")
    tasks = db.relationship("CollectionTask", back_populates="sub_office", lazy="select")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "code": self.code,
            "contact_email": self.contact_email,
            "contact_phone": self.contact_phone,
            "address": self.address,
            "is_active": self.is_active,
            "created_at": format_utc_iso(self.created_at),
            "updated_at": format_utc_iso(self.updated_at),
        }


class User(db.Model):
    __tablename__ = "users"

    VALID_ROLES = ("admin", "sub_office", "collector", "citizen")

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), nullable=False, index=True)
    is_super_admin = db.Column(db.Boolean, nullable=False, default=False)
    phone = db.Column(db.String(40), nullable=True)
    sub_office_id = db.Column(db.Integer, db.ForeignKey("sub_offices.id"), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(UTCDateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    sub_office = db.relationship("SubOffice", back_populates="users")
    citizen_reports = db.relationship(
        "WasteReport",
        foreign_keys="WasteReport.citizen_id",
        back_populates="citizen",
        lazy="select",
    )
    collector_tasks = db.relationship(
        "CollectionTask",
        foreign_keys="CollectionTask.collector_id",
        back_populates="collector",
        lazy="select",
    )
    assigned_tasks = db.relationship(
        "CollectionTask",
        foreign_keys="CollectionTask.assigned_by_id",
        back_populates="assigned_by",
        lazy="select",
    )
    audit_logs = db.relationship("AuditLog", back_populates="user", lazy="select")

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def to_dict(self, include_contact: bool = True) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "role": self.role,
            "is_super_admin": bool(self.is_super_admin) if self.role == "admin" else False,
            "sub_office_id": self.sub_office_id,
            "sub_office_name": self.sub_office.name if self.sub_office else None,
            "is_active": self.is_active,
            "created_at": format_utc_iso(self.created_at),
        }
        if include_contact:
            data["phone"] = self.phone
        return data


class Area(db.Model):
    __tablename__ = "areas"

    VALID_BOUNDARY_TYPES = ("circle", "polygon")

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    description = db.Column(db.String(255), nullable=True)
    boundary_type = db.Column(db.String(20), nullable=False, default="circle")
    center_lat = db.Column(db.Float, nullable=True)
    center_lng = db.Column(db.Float, nullable=True)
    radius_meters = db.Column(db.Float, nullable=True)
    geojson_boundary = db.Column(db.Text, nullable=True)
    sub_office_id = db.Column(db.Integer, db.ForeignKey("sub_offices.id"), nullable=True)
    created_at = db.Column(UTCDateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    sub_office = db.relationship("SubOffice", back_populates="areas")
    reports = db.relationship("WasteReport", back_populates="area", lazy="select")

    def get_geojson(self):
        if not self.geojson_boundary:
            return None
        try:
            return json.loads(self.geojson_boundary)
        except json.JSONDecodeError:
            return None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "boundary_type": self.boundary_type,
            "center_lat": self.center_lat,
            "center_lng": self.center_lng,
            "radius_meters": self.radius_meters,
            "geojson_boundary": self.get_geojson(),
            "sub_office_id": self.sub_office_id,
            "sub_office_name": self.sub_office.name if self.sub_office else None,
            "created_at": format_utc_iso(self.created_at),
            "updated_at": format_utc_iso(self.updated_at),
        }


class WasteReport(db.Model):
    __tablename__ = "waste_reports"

    VALID_STATUSES = (
        "reported",
        "accepted",
        "under_review",
        "pending_verification",
        "assigned",
        "in_progress",
        "collected",
        "retry_required",
        "awaiting_review",
        "returned_to_staff",
        "completed",
        "unable_to_collect",
        "duplicate_confirmed",
        "rejected",
        "closed",
    )
    VALID_REVIEW_STATES = ("pending", "clear", "duplicate_flagged", "duplicate_confirmed", "dismissed")
    VALID_AI_STATUSES = ("pending", "unavailable", "completed", "failed")
    VALID_PRIORITIES = ("CRITICAL", "HIGH", "MEDIUM", "NORMAL")
    VALID_LOCATION_SOURCES = ("gps", "manual_map", "manual_address", "manual_coordinates")

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(
        db.String(32), nullable=False, unique=True, index=True, default=generate_public_report_id
    )
    citizen_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    media_type = db.Column(db.String(20), nullable=False, default="image")
    image_path = db.Column(db.String(255), nullable=True)
    video_path = db.Column(db.String(255), nullable=True)
    image_sha256 = db.Column(db.String(64), nullable=True, index=True)
    image_phash = db.Column(db.String(64), nullable=True)
    image_embedding = db.Column(db.Text, nullable=True)

    latitude = db.Column(db.Float, nullable=False, index=True)
    longitude = db.Column(db.Float, nullable=False, index=True)
    location_source = db.Column(db.String(30), nullable=False, default="gps")
    gps_accuracy_meters = db.Column(db.Float, nullable=True)
    manual_address = db.Column(db.String(255), nullable=True)
    description = db.Column(db.Text, nullable=True)

    area_id = db.Column(db.Integer, db.ForeignKey("areas.id"), nullable=True, index=True)
    sub_office_id = db.Column(db.Integer, db.ForeignKey("sub_offices.id"), nullable=True, index=True)

    status = db.Column(db.String(40), nullable=False, default="reported", index=True)
    review_state = db.Column(db.String(40), nullable=False, default="pending")
    priority = db.Column(db.String(20), nullable=True, default="NORMAL", index=True)
    duplicate_status = db.Column(db.String(40), nullable=True, default="none")
    duplicate_of_report_id = db.Column(db.String(32), nullable=True)
    location_validation_status = db.Column(
        db.String(50), nullable=True, default="location_verification_required"
    )
    eligibility_status = db.Column(db.String(40), nullable=True, default="eligible")
    verification_status = db.Column(db.String(50), nullable=True, default="unverified")

    # Modular AI analysis fields (explicitly distinguish unavailable/placeholder vs real predictions)
    ai_status = db.Column(db.String(30), nullable=False, default="pending")
    ai_is_placeholder = db.Column(db.Boolean, nullable=False, default=False)
    ai_model_name = db.Column(db.String(100), nullable=True)
    ai_model_version = db.Column(db.String(64), nullable=True)
    ai_dataset_version = db.Column(db.String(64), nullable=True)
    ai_fill_level = db.Column(db.String(80), nullable=True)
    ai_category = db.Column(db.String(120), nullable=True)
    ai_confidence = db.Column(db.Float, nullable=True)
    ai_severity = db.Column(db.String(30), nullable=True)
    ai_hazard_classification = db.Column(db.String(120), nullable=True)
    ai_living_being_status = db.Column(db.String(120), nullable=True)
    ai_explanation = db.Column(db.Text, nullable=True)
    ai_summary = db.Column(db.Text, nullable=True)
    ai_error = db.Column(db.String(255), nullable=True)
    ai_analyzed_at = db.Column(UTCDateTime, nullable=True)

    client_captured_at = db.Column(UTCDateTime, nullable=True)
    created_at = db.Column(UTCDateTime, nullable=False, default=utc_now, index=True)
    updated_at = db.Column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )
    completed_at = db.Column(UTCDateTime, nullable=True)

    citizen = db.relationship("User", foreign_keys=[citizen_id], back_populates="citizen_reports")
    area = db.relationship("Area", back_populates="reports")
    sub_office = db.relationship("SubOffice", back_populates="reports")
    tasks = db.relationship(
        "CollectionTask", back_populates="report", order_by="CollectionTask.assigned_at.desc()"
    )
    status_history = db.relationship(
        "TaskStatusHistory",
        back_populates="report",
        order_by="TaskStatusHistory.created_at.asc()",
        lazy="select",
    )
    duplicate_matches = db.relationship(
        "DuplicateCandidate",
        foreign_keys="DuplicateCandidate.report_id",
        back_populates="report",
        lazy="select",
    )

    def to_public_dict(self, include_completion_photo: bool = False, include_timeline: bool = False) -> dict:
        """Serialize report safely for public/citizen views without private staff PII."""
        latest_task = self.tasks[0] if self.tasks else None
        completed_at = self.completed_at or (
            latest_task.completed_at if latest_task and latest_task.status == "Completed" else None
        )
        data = {
            "id": self.id,
            "public_id": self.public_id,
            "media_type": self.media_type,
            "image_url": f"/api/public/media/{self.image_path}" if self.image_path else None,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "location_source": self.location_source or "gps",
            "gps_accuracy_meters": self.gps_accuracy_meters,
            "manual_address": self.manual_address,
            "description": self.description,
            "area_id": self.area_id,
            "area_name": self.area.name if self.area else None,
            "sub_office_id": self.sub_office_id,
            "sub_office_name": self.sub_office.name if self.sub_office else None,
            "service_area_matched": bool(self.area_id),
            "status": self.status,
            "review_state": self.review_state,
            "priority": self.priority or "NORMAL",
            "duplicate_status": self.duplicate_status or "none",
            "duplicate_of_report_id": self.duplicate_of_report_id,
            "location_validation_status": self.location_validation_status,
            "eligibility_status": self.eligibility_status or "eligible",
            "verification_status": self.verification_status or "unverified",
            "has_completion_photo": bool(latest_task and latest_task.completion_photo_path),
            "completed_at": format_utc_iso(completed_at),
            "ai_analysis": {
                "status": self.ai_status,
                "is_placeholder": self.ai_is_placeholder,
                "model_name": self.ai_model_name,
                "model_version": self.ai_model_version,
                "dataset_version": self.ai_dataset_version,
                "fill_level": self.ai_fill_level,
                "category": self.ai_category,
                "confidence": self.ai_confidence,
                "severity": self.ai_severity,
                "hazard_classification": self.ai_hazard_classification,
                "living_being_status": self.ai_living_being_status,
                "explanation": self.ai_explanation,
                "summary": self.ai_summary,
                "error": self.ai_error,
                "analyzed_at": format_utc_iso(self.ai_analyzed_at),
            },
            "client_captured_at": format_utc_iso(self.client_captured_at),
            "created_at": format_utc_iso(self.created_at),
            "updated_at": format_utc_iso(self.updated_at),
        }
        if include_completion_photo and latest_task and latest_task.completion_photo_path:
            data["completion_photo_url"] = f"/api/media/{latest_task.completion_photo_path}"
        else:
            data["completion_photo_url"] = None

        if include_timeline:
            data["public_timeline"] = [h.to_public_dict() for h in self.status_history]
        return data

    def to_internal_dict(self) -> dict:
        data = self.to_public_dict(include_completion_photo=True, include_timeline=True)
        latest_task = self.tasks[0] if self.tasks else None
        data["citizen_id"] = self.citizen_id
        data["citizen_name"] = self.citizen.name if self.citizen else None
        data["latest_task"] = latest_task.to_dict(include_report=False) if latest_task else None
        return data


class DuplicateCandidate(db.Model):
    __tablename__ = "duplicate_candidates"

    VALID_REVIEW_STATUSES = ("pending", "confirmed_duplicate", "dismissed")

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("waste_reports.id"), nullable=False, index=True)
    candidate_report_id = db.Column(
        db.Integer, db.ForeignKey("waste_reports.id"), nullable=False, index=True
    )
    distance_meters = db.Column(db.Float, nullable=False)
    image_similarity = db.Column(db.Float, nullable=True)
    review_status = db.Column(db.String(30), nullable=False, default="pending", index=True)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    review_note = db.Column(db.String(255), nullable=True)
    created_at = db.Column(UTCDateTime, nullable=False, default=utc_now)
    reviewed_at = db.Column(UTCDateTime, nullable=True)

    report = db.relationship(
        "WasteReport", foreign_keys=[report_id], back_populates="duplicate_matches"
    )
    candidate_report = db.relationship("WasteReport", foreign_keys=[candidate_report_id])
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "report_id": self.report_id,
            "candidate_report_id": self.candidate_report_id,
            "report": self.report.to_public_dict() if self.report else None,
            "candidate_report": (
                self.candidate_report.to_public_dict() if self.candidate_report else None
            ),
            "distance_meters": round(self.distance_meters, 2),
            "image_similarity": (
                round(self.image_similarity, 4) if self.image_similarity is not None else None
            ),
            "review_status": self.review_status,
            "reviewed_by_id": self.reviewed_by_id,
            "reviewed_by_name": self.reviewed_by.name if self.reviewed_by else None,
            "review_note": self.review_note,
            "created_at": format_utc_iso(self.created_at),
            "reviewed_at": format_utc_iso(self.reviewed_at),
        }


class CollectionTask(db.Model):
    __tablename__ = "collection_tasks"

    VALID_STATUSES = (
        "Assigned",
        "In Progress",
        "Collected",
        "Retry Required",
        "Awaiting Local Authority Review",
        "Returned to Staff",
        "Completed",
        "Unable to Collect",
    )

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("waste_reports.id"), nullable=False, index=True)
    collector_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    assigned_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    sub_office_id = db.Column(db.Integer, db.ForeignKey("sub_offices.id"), nullable=True, index=True)

    status = db.Column(db.String(40), nullable=False, default="Assigned", index=True)
    assignment_notes = db.Column(db.Text, nullable=True)
    completion_note = db.Column(db.Text, nullable=True)
    completion_photo_path = db.Column(db.String(255), nullable=True)

    attempt_count = db.Column(db.Integer, nullable=False, default=0)
    total_attempts = db.Column(db.Integer, nullable=False, default=0)
    return_count = db.Column(db.Integer, nullable=False, default=0)
    last_ai_outcome = db.Column(db.String(40), nullable=True)
    last_ai_confidence = db.Column(db.Float, nullable=True)
    last_ai_explanation = db.Column(db.Text, nullable=True)

    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_at = db.Column(UTCDateTime, nullable=True)
    review_decision = db.Column(db.String(40), nullable=True)
    review_reason = db.Column(db.Text, nullable=True)

    assigned_at = db.Column(UTCDateTime, nullable=False, default=utc_now)
    started_at = db.Column(UTCDateTime, nullable=True)
    collected_at = db.Column(UTCDateTime, nullable=True)
    updated_at = db.Column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )
    completed_at = db.Column(UTCDateTime, nullable=True)

    report = db.relationship("WasteReport", back_populates="tasks")
    collector = db.relationship(
        "User", foreign_keys=[collector_id], back_populates="collector_tasks"
    )
    assigned_by = db.relationship(
        "User", foreign_keys=[assigned_by_id], back_populates="assigned_tasks"
    )
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])
    sub_office = db.relationship("SubOffice", back_populates="tasks")
    photo_attempts = db.relationship(
        "TaskPhotoAttempt",
        back_populates="task",
        order_by="TaskPhotoAttempt.created_at.asc()",
        lazy="select",
    )
    status_history = db.relationship(
        "TaskStatusHistory",
        back_populates="task",
        order_by="TaskStatusHistory.created_at.asc()",
        lazy="select",
    )

    def to_dict(self, include_report: bool = True) -> dict:
        can_submit_collection = self.status in (
            "Assigned",
            "In Progress",
            "Returned to Staff",
        )

        data = {
            "id": self.id,
            "report_id": self.report_id,
            "report_public_id": self.report.public_id if self.report else None,
            "collector_id": self.collector_id,
            "collector_name": self.collector.name if self.collector else None,
            "assigned_by_id": self.assigned_by_id,
            "assigned_by_name": self.assigned_by.name if self.assigned_by else None,
            "sub_office_id": self.sub_office_id,
            "sub_office_name": self.sub_office.name if self.sub_office else None,
            "sub_office_code": self.sub_office.code if self.sub_office else None,
            "status": self.status,
            "assignment_notes": self.assignment_notes,
            "completion_note": self.completion_note,
            "completion_photo_url": (
                f"/api/media/{self.completion_photo_path}"
                if self.completion_photo_path
                else None
            ),
            "attempt_count": self.attempt_count,
            "total_attempts": self.total_attempts,
            "return_count": self.return_count,
            "can_submit_collection": can_submit_collection,
            "reviewed_by_id": self.reviewed_by_id,
            "reviewed_by_name": self.reviewed_by.name if self.reviewed_by else None,
            "reviewed_at": format_utc_iso(self.reviewed_at),
            "review_decision": self.review_decision,
            "review_reason": self.review_reason,
            "photo_attempts": [pa.to_dict() for pa in self.photo_attempts],
            "status_history": [sh.to_internal_dict() for sh in self.status_history],
            "assigned_at": format_utc_iso(self.assigned_at),
            "started_at": format_utc_iso(self.started_at),
            "collected_at": format_utc_iso(self.collected_at),
            "updated_at": format_utc_iso(self.updated_at),
            "completed_at": format_utc_iso(self.completed_at),
        }
        if include_report and self.report:
            data["report"] = self.report.to_public_dict(include_completion_photo=True)
        return data


class TaskPhotoAttempt(db.Model):
    __tablename__ = "task_photo_attempts"

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("collection_tasks.id"), nullable=False, index=True)
    report_id = db.Column(db.Integer, db.ForeignKey("waste_reports.id"), nullable=False, index=True)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    attempt_number = db.Column(db.Integer, nullable=False, default=1)
    cycle_number = db.Column(db.Integer, nullable=False, default=1)
    photo_path = db.Column(db.String(255), nullable=False)
    image_sha256 = db.Column(db.String(64), nullable=True)
    notes = db.Column(db.Text, nullable=True)

    ai_status = db.Column(db.String(30), nullable=False, default="pending")
    ai_predicted_class = db.Column(db.String(40), nullable=True)
    ai_outcome = db.Column(db.String(40), nullable=True)
    ai_confidence = db.Column(db.Float, nullable=True)
    ai_threshold = db.Column(db.Float, nullable=True)
    ai_model_name = db.Column(db.String(100), nullable=True)
    ai_model_version = db.Column(db.String(64), nullable=True)
    ai_is_validated = db.Column(db.Boolean, nullable=False, default=False)
    ai_explanation = db.Column(db.Text, nullable=True)
    resulting_task_status = db.Column(db.String(40), nullable=True)
    client_captured_at = db.Column(UTCDateTime, nullable=True)
    ai_analyzed_at = db.Column(UTCDateTime, nullable=True)
    created_at = db.Column(UTCDateTime, nullable=False, default=utc_now, index=True)

    task = db.relationship("CollectionTask", back_populates="photo_attempts")
    uploaded_by = db.relationship("User", foreign_keys=[uploaded_by_id])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "report_id": self.report_id,
            "uploaded_by_id": self.uploaded_by_id,
            "uploaded_by_name": self.uploaded_by.name if self.uploaded_by else None,
            "attempt_number": self.attempt_number,
            "cycle_number": self.cycle_number,
            "photo_url": f"/api/media/{self.photo_path}" if self.photo_path else None,
            "notes": self.notes,
            "resulting_task_status": self.resulting_task_status,
            "client_captured_at": format_utc_iso(self.client_captured_at),
            "created_at": format_utc_iso(self.created_at),
        }


class TaskStatusHistory(db.Model):
    __tablename__ = "task_status_history"

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("waste_reports.id"), nullable=False, index=True)
    task_id = db.Column(db.Integer, db.ForeignKey("collection_tasks.id"), nullable=True, index=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    actor_role = db.Column(db.String(30), nullable=True)
    event_type = db.Column(db.String(60), nullable=False)
    from_status = db.Column(db.String(40), nullable=True)
    to_status = db.Column(db.String(40), nullable=True)
    public_summary = db.Column(db.String(255), nullable=False)
    internal_note = db.Column(db.Text, nullable=True)
    created_at = db.Column(UTCDateTime, nullable=False, default=utc_now, index=True)

    report = db.relationship("WasteReport", back_populates="status_history")
    task = db.relationship("CollectionTask", back_populates="status_history")
    actor = db.relationship("User", foreign_keys=[actor_id])

    def to_public_dict(self) -> dict:
        return {
            "id": self.id,
            "event_type": self.event_type,
            "to_status": self.to_status,
            "summary": self.public_summary,
            "created_at": format_utc_iso(self.created_at),
        }

    def to_internal_dict(self) -> dict:
        return {
            **self.to_public_dict(),
            "from_status": self.from_status,
            "actor_id": self.actor_id,
            "actor_name": self.actor.name if self.actor else "System",
            "actor_role": self.actor_role,
            "internal_note": self.internal_note,
        }


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    action = db.Column(db.String(80), nullable=False, index=True)
    entity_type = db.Column(db.String(60), nullable=False)
    entity_id = db.Column(db.String(64), nullable=False)
    details = db.Column(db.Text, nullable=True)
    created_at = db.Column(UTCDateTime, nullable=False, default=utc_now, index=True)

    user = db.relationship("User", back_populates="audit_logs")

    def to_dict(self) -> dict:
        parsed_details = self.details
        if self.details:
            try:
                parsed_details = json.loads(self.details)
            except json.JSONDecodeError:
                parsed_details = self.details
        return {
            "id": self.id,
            "user_id": self.user_id,
            "user_name": self.user.name if self.user else "System",
            "user_role": self.user.role if self.user else None,
            "action": self.action,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "details": parsed_details,
            "created_at": format_utc_iso(self.created_at),
        }


class SystemSetting(db.Model):
    __tablename__ = "system_settings"

    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.Text, nullable=False)
    updated_at = db.Column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "value": self.value,
            "updated_at": format_utc_iso(self.updated_at),
        }
