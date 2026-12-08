from datetime import datetime, timezone
from flask import jsonify


def error_response(message: str, status_code: int = 400, details=None):
    """Build a consistent JSON error response."""
    payload = {"error": message}
    if details is not None:
        payload["details"] = details
    return jsonify(payload), status_code


def parse_positive_int(value, field_name: str = "id") -> int:
    """Parse a required positive integer parameter or raise ValueError."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid {field_name}; expected a valid integer.")
    if parsed <= 0:
        raise ValueError(f"Invalid {field_name}; expected a positive integer.")
    return parsed


def parse_optional_client_timestamp(raw_value: str | None) -> datetime | None:
    """Parse an optional non-authoritative client capture ISO-8601 timestamp into UTC."""
    if not raw_value or not str(raw_value).strip():
        return None
    cleaned = str(raw_value).strip()
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
