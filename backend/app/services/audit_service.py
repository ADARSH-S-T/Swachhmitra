import json
from ..extensions import db
from ..models import AuditLog


def record_audit_log(
    action: str,
    entity_type: str,
    entity_id,
    user_id=None,
    details=None,
    commit: bool = False,
) -> AuditLog:
    """Create an AuditLog entry for significant state or assignment changes."""
    serialized_details = None
    if details is not None:
        serialized_details = details if isinstance(details, str) else json.dumps(details)

    entry = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=serialized_details,
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry
