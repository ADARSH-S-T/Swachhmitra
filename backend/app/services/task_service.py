import threading
from ..extensions import db
from ..models import CollectionTask, TaskPhotoAttempt, TaskStatusHistory, User, WasteReport, utc_now
from ..utils.validators import parse_optional_client_timestamp
from .audit_service import record_audit_log
from .storage_service import (
    FileValidationError,
    resolve_safe_upload_path,
    save_validated_image_bytes,
    validate_image_upload,
)

_TASK_TX_LOCK = threading.Lock()


class TaskServiceError(ValueError):
    """Domain validation error for collection task operations."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


TASK_TO_REPORT_STATUS = {
    "Assigned": "assigned",
    "In Progress": "in_progress",
    "Collected": "collected",
    "Retry Required": "retry_required",
    "Awaiting Local Authority Review": "awaiting_review",
    "Returned to Staff": "returned_to_staff",
    "Completed": "completed",
    "Unable to Collect": "unable_to_collect",
}

TERMINAL_OR_NON_ASSIGNABLE_REPORT_STATUSES = (
    "completed",
    "closed",
    "duplicate_confirmed",
    "rejected",
)


def record_status_history(
    *,
    report_id: int,
    task_id: int | None,
    event_type: str,
    from_status: str | None,
    to_status: str | None,
    public_summary: str,
    actor: User | None = None,
    internal_note: str | None = None,
) -> TaskStatusHistory:
    """Append an entry to TaskStatusHistory for unified timeline tracking."""
    entry = TaskStatusHistory(
        report_id=report_id,
        task_id=task_id,
        actor_id=actor.id if actor else None,
        actor_role=actor.role if actor else "system",
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        public_summary=public_summary[:255],
        internal_note=internal_note,
    )
    db.session.add(entry)
    return entry


def assign_collection_task(
    report: WasteReport,
    collector: User,
    assigned_by: User,
    assignment_notes: str | None = None,
    enforced_sub_office_id: int | None = None,
) -> CollectionTask:
    """Create a CollectionTask after enforcing sub-office, collector, and duplicate-task invariants."""
    with _TASK_TX_LOCK:
        if report.status in TERMINAL_OR_NON_ASSIGNABLE_REPORT_STATUSES:
            raise TaskServiceError(
                f"Cannot assign a task to a report with status '{report.status}'.", 400
            )

        report_effective_sub_office_id = (
            report.sub_office_id
            if report.sub_office_id is not None
            else (report.area.sub_office_id if report.area else None)
        )
        if enforced_sub_office_id is not None and report_effective_sub_office_id != enforced_sub_office_id:
            raise TaskServiceError("You cannot assign tasks for reports outside your sub-office.", 403)

        if not collector or not collector.is_active or collector.role != "collector":
            raise TaskServiceError("Selected user is not an active staff collector.", 400)

        target_sub_office_id = (
            enforced_sub_office_id if enforced_sub_office_id is not None else report_effective_sub_office_id
        )
        if target_sub_office_id is not None and collector.sub_office_id != target_sub_office_id:
            raise TaskServiceError(
                "Staff member does not belong to the report's assigned Local Authority.", 403
            )

        active_existing = CollectionTask.query.filter(
            CollectionTask.report_id == report.id,
            CollectionTask.status.notin_(("Completed", "Unable to Collect")),
        ).first()
        if active_existing:
            raise TaskServiceError(
                f"Report {report.public_id} already has active task #{active_existing.id}. Reassign it instead.",
                409,
            )

        if report.sub_office_id is None and target_sub_office_id is not None:
            report.sub_office_id = target_sub_office_id
        elif report.sub_office_id is None and collector.sub_office_id is not None:
            report.sub_office_id = collector.sub_office_id
            target_sub_office_id = collector.sub_office_id

        prev_report_status = report.status
        task = CollectionTask(
            report_id=report.id,
            collector_id=collector.id,
            assigned_by_id=assigned_by.id,
            sub_office_id=target_sub_office_id,
            status="Assigned",
            assignment_notes=(assignment_notes or "").strip() or None,
        )
        db.session.add(task)
        report.status = "assigned"
        db.session.flush()

        record_status_history(
            report_id=report.id,
            task_id=task.id,
            event_type="TASK_ASSIGNED",
            from_status=prev_report_status,
            to_status="Assigned",
            public_summary="Collection task assigned to local sanitation team.",
            actor=assigned_by,
            internal_note=task.assignment_notes,
        )

        record_audit_log(
            action="ASSIGN_TASK",
            entity_type="CollectionTask",
            entity_id=task.id,
            user_id=assigned_by.id,
            details={
                "report_id": report.public_id,
                "collector_id": collector.id,
                "collector_name": collector.name,
                "sub_office_id": target_sub_office_id,
            },
        )
        return task


def reassign_collection_task(
    task: CollectionTask,
    new_collector: User,
    actor: User,
    assignment_notes: str | None = None,
    enforced_sub_office_id: int | None = None,
) -> CollectionTask:
    """Reassign an existing non-completed task to a different collector in the same sub-office."""
    with _TASK_TX_LOCK:
        if enforced_sub_office_id is not None and task.sub_office_id != enforced_sub_office_id:
            raise TaskServiceError("You cannot reassign tasks belonging to another Local Authority.", 403)

        if task.status in ("Collected", "Awaiting Local Authority Review", "Completed"):
            raise TaskServiceError(
                f"Cannot reassign a task with status '{task.status}'.", 400
            )

        if not new_collector or not new_collector.is_active or new_collector.role != "collector":
            raise TaskServiceError("Selected user is not an active staff collector.", 400)

        if task.sub_office_id is not None and new_collector.sub_office_id != task.sub_office_id:
            raise TaskServiceError("New staff member must belong to the same Local Authority.", 403)

        previous_collector_id = task.collector_id
        prev_status = task.status
        task.collector_id = new_collector.id
        task.assigned_by_id = actor.id
        task.status = "Assigned"
        task.completed_at = None
        if assignment_notes is not None:
            task.assignment_notes = assignment_notes.strip() or None
        if task.report:
            task.report.status = "assigned"

        record_status_history(
            report_id=task.report_id,
            task_id=task.id,
            event_type="TASK_REASSIGNED",
            from_status=prev_status,
            to_status="Assigned",
            public_summary="Collection task reassigned within local sanitation team.",
            actor=actor,
            internal_note=task.assignment_notes,
        )

        record_audit_log(
            action="REASSIGN_TASK",
            entity_type="CollectionTask",
            entity_id=task.id,
            user_id=actor.id,
            details={
                "previous_collector_id": previous_collector_id,
                "new_collector_id": new_collector.id,
                "new_collector_name": new_collector.name,
            },
        )
        return task


def _assert_collector_ownership(task: CollectionTask, collector: User) -> None:
    if task.collector_id != collector.id:
        raise TaskServiceError("You are not assigned to this task.", 403)
    if collector.sub_office_id is not None and task.sub_office_id != collector.sub_office_id:
        raise TaskServiceError("You cannot access tasks from another Local Authority.", 403)


def start_collection_task(task: CollectionTask, collector: User) -> CollectionTask:
    """Transition an Assigned or Returned to Staff task to In Progress."""
    with _TASK_TX_LOCK:
        _assert_collector_ownership(task, collector)
        if task.status not in ("Assigned", "Returned to Staff"):
            raise TaskServiceError(
                f"Cannot start task from status '{task.status}'.", 400
            )
        prev_status = task.status
        task.status = "In Progress"
        if task.started_at is None:
            task.started_at = utc_now()
        if task.report:
            task.report.status = "in_progress"

        record_status_history(
            report_id=task.report_id,
            task_id=task.id,
            event_type="TASK_STARTED",
            from_status=prev_status,
            to_status="In Progress",
            public_summary="Field team started waste collection.",
            actor=collector,
        )
        record_audit_log(
            action="UPDATE_TASK_STATUS",
            entity_type="CollectionTask",
            entity_id=task.id,
            user_id=collector.id,
            details={
                "previous_status": prev_status,
                "new_status": "In Progress",
                "report_id": task.report.public_id if task.report else task.report_id,
            },
        )
        return task


def submit_collection_photo_for_review(
    task: CollectionTask,
    collector: User,
    photo_file=None,
    completion_note: str | None = None,
    pre_saved_photo_path: str | None = None,
    client_captured_at: str | None = None,
) -> tuple[CollectionTask, TaskPhotoAttempt]:
    """Submit a required collection photo and route directly to Local Authority manual review."""
    with _TASK_TX_LOCK:
        _assert_collector_ownership(task, collector)

        allowed_submit_states = ("Assigned", "In Progress", "Returned to Staff")
        if task.status not in allowed_submit_states:
            raise TaskServiceError(
                f"Cannot submit collection photo when task status is '{task.status}'.", 400
            )

        photo_sha256 = None
        if pre_saved_photo_path:
            if resolve_safe_upload_path(pre_saved_photo_path) is None:
                raise TaskServiceError("Saved collection photo could not be located.", 400)
            saved_rel_path = pre_saved_photo_path
        else:
            if photo_file is None or not getattr(photo_file, "filename", None):
                raise TaskServiceError(
                    "A collection photo is required when submitting a task as Collected.", 400
                )
            try:
                validated = validate_image_upload(photo_file)
                photo_sha256 = validated.get("image_sha256")
                saved_rel_path = save_validated_image_bytes(
                    validated["raw_bytes"], validated["ext"], subfolder="completions"
                )
            except FileValidationError as exc:
                raise TaskServiceError(str(exc), 400)

        prev_status = task.status
        now = utc_now()
        cycle_number = (task.return_count or 0) + 1
        task.attempt_count = (task.attempt_count or 0) + 1
        task.total_attempts = (task.total_attempts or 0) + 1

        task.status = "Awaiting Local Authority Review"
        task.collected_at = now
        task.completion_photo_path = saved_rel_path
        task.last_ai_outcome = None
        task.last_ai_confidence = None
        task.last_ai_explanation = None
        if completion_note is not None:
            task.completion_note = completion_note.strip() or None
        if task.report:
            task.report.status = "awaiting_review"

        attempt = TaskPhotoAttempt(
            task_id=task.id,
            report_id=task.report_id,
            uploaded_by_id=collector.id,
            attempt_number=task.total_attempts,
            cycle_number=cycle_number,
            photo_path=saved_rel_path,
            image_sha256=photo_sha256,
            notes=(completion_note or "").strip() or None,
            ai_status="manual_review_only",
            ai_predicted_class=None,
            ai_outcome=None,
            ai_confidence=None,
            ai_threshold=None,
            ai_model_name=None,
            ai_model_version=None,
            ai_is_validated=False,
            ai_explanation=None,
            resulting_task_status="Awaiting Local Authority Review",
            client_captured_at=parse_optional_client_timestamp(client_captured_at),
            ai_analyzed_at=None,
            created_at=now,
        )
        db.session.add(attempt)
        db.session.flush()

        record_status_history(
            report_id=task.report_id,
            task_id=task.id,
            event_type="COLLECTION_SUBMITTED",
            from_status=prev_status,
            to_status="Collected",
            public_summary="Collection photo submitted by field staff.",
            actor=collector,
            internal_note=attempt.notes,
        )
        record_status_history(
            report_id=task.report_id,
            task_id=task.id,
            event_type="ROUTED_TO_MANUAL_REVIEW",
            from_status="Collected",
            to_status="Awaiting Local Authority Review",
            public_summary="Submitted collection photo awaiting Local Authority review.",
            actor=collector,
            internal_note=attempt.notes,
        )

        record_audit_log(
            action="UPDATE_TASK_STATUS",
            entity_type="CollectionTask",
            entity_id=task.id,
            user_id=collector.id,
            details={
                "previous_status": prev_status,
                "new_status": task.status,
                "report_id": task.report.public_id if task.report else task.report_id,
                "attempt_number": task.total_attempts,
                "verification_mode": "manual_review",
                "has_completion_photo": True,
            },
        )
        db.session.commit()
        return task, attempt


def review_collection_task(
    task: CollectionTask,
    reviewer: User,
    decision: str,
    reason: str | None = None,
    enforced_sub_office_id: int | None = None,
) -> CollectionTask:
    """Allow an authorized Local Authority (or Admin) to approve completion or return to staff."""
    with _TASK_TX_LOCK:
        if enforced_sub_office_id is not None and task.sub_office_id != enforced_sub_office_id:
            raise TaskServiceError("You cannot review tasks belonging to another Local Authority.", 403)

        if task.status != "Awaiting Local Authority Review":
            raise TaskServiceError(
                f"Task must be in 'Awaiting Local Authority Review' status (currently '{task.status}').",
                400,
            )

        clean_decision = (decision or "").strip().lower()
        clean_reason = (reason or "").strip()

        if clean_decision not in ("approve", "return"):
            raise TaskServiceError("Review decision must be 'approve' or 'return'.", 400)

        if clean_decision == "return" and not clean_reason:
            raise TaskServiceError(
                "A reason or instructions are required when returning a task to staff.", 400
            )

        now = utc_now()
        task.reviewed_by_id = reviewer.id
        task.reviewed_at = now
        task.review_reason = clean_reason or None

        if clean_decision == "approve":
            task.review_decision = "approved"
            task.status = "Completed"
            task.completed_at = now
            if task.report:
                task.report.status = "completed"
                task.report.completed_at = now
            record_status_history(
                report_id=task.report_id,
                task_id=task.id,
                event_type="MANUAL_REVIEW_APPROVED",
                from_status="Awaiting Local Authority Review",
                to_status="Completed",
                public_summary="Local Authority approved collection completion.",
                actor=reviewer,
                internal_note=clean_reason or None,
            )
        else:
            task.review_decision = "returned"
            task.status = "Returned to Staff"
            task.return_count = (task.return_count or 0) + 1
            task.attempt_count = 0
            task.completed_at = None
            if task.report:
                task.report.status = "returned_to_staff"
                task.report.completed_at = None
            record_status_history(
                report_id=task.report_id,
                task_id=task.id,
                event_type="MANUAL_REVIEW_RETURNED",
                from_status="Awaiting Local Authority Review",
                to_status="Returned to Staff",
                public_summary="Task returned to field staff for further action.",
                actor=reviewer,
                internal_note=clean_reason,
            )

        record_audit_log(
            action="MANUAL_REVIEW_TASK",
            entity_type="CollectionTask",
            entity_id=task.id,
            user_id=reviewer.id,
            details={
                "decision": clean_decision,
                "reason": clean_reason,
                "resulting_status": task.status,
                "report_id": task.report.public_id if task.report else task.report_id,
            },
        )
        return task


def update_collector_task_status(
    task: CollectionTask,
    collector: User,
    new_status: str,
    completion_note: str | None = None,
    completion_photo_path: str | None = None,
    photo_file=None,
    client_captured_at: str | None = None,
) -> CollectionTask:
    """Enforce strict staff transition rules on status updates."""
    _assert_collector_ownership(task, collector)

    if new_status == "In Progress":
        return start_collection_task(task, collector)

    if new_status == "Collected":
        updated_task, _attempt = submit_collection_photo_for_review(
            task=task,
            collector=collector,
            photo_file=photo_file,
            completion_note=completion_note,
            pre_saved_photo_path=completion_photo_path,
            client_captured_at=client_captured_at,
        )
        return updated_task

    if new_status == "Completed":
        raise TaskServiceError(
            "Staff cannot mark a task Completed directly; Local Authority manual review is required.",
            403,
        )

    raise TaskServiceError(
        f"Staff cannot transition a task directly to '{new_status}'. Submit 'In Progress' or 'Collected' with a clean-bin photo.",
        400,
    )
