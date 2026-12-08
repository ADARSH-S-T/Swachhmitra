from datetime import datetime, timedelta, timezone
from functools import wraps
import jwt
from flask import current_app, g, request
from .extensions import db
from .models import User
from .utils.validators import error_response


def create_access_token(user: User) -> str:
    """Issue a signed JWT access token for an authenticated user."""
    now = datetime.now(timezone.utc)
    expires_hours = int(current_app.config.get("JWT_EXPIRES_HOURS", 24))
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "sub_office_id": user.sub_office_id,
        "iat": now,
        "exp": now + timedelta(hours=expires_hours),
    }
    return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")


def decode_access_token(token: str) -> dict:
    """Decode and verify a JWT access token."""
    return jwt.decode(token, current_app.config["JWT_SECRET_KEY"], algorithms=["HS256"])


def authenticate_request_user(allow_query_token: bool = False) -> tuple[User | None, tuple | None]:
    """Authenticate user from Authorization Bearer header (or optional query token for media)."""
    auth_header = request.headers.get("Authorization", "")
    token = ""
    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1].strip()
    elif allow_query_token:
        token = (request.args.get("token") or "").strip()

    if not token:
        return None, error_response("Authentication token is required.", 401)

    try:
        payload = decode_access_token(token)
        user_id = int(payload.get("sub"))
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, TypeError, ValueError):
        return None, error_response("Invalid or expired authentication token.", 401)

    user = db.session.get(User, user_id)
    if not user or not user.is_active:
        return None, error_response("User account is inactive or no longer exists.", 401)

    if not user.role or user.role not in User.VALID_ROLES:
        return None, error_response(
            "Your account has no assigned role. Please contact an administrator.", 403
        )

    return user, None


def get_optional_authenticated_user() -> User | None:
    """Return authenticated user if Bearer header is present and valid, else None."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    user, err = authenticate_request_user(allow_query_token=False)
    if err is not None:
        return None
    return user


def require_auth(*allowed_roles: str):
    """Decorator enforcing valid JWT authentication and optional role membership."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user, err = authenticate_request_user(allow_query_token=False)
            if err is not None:
                return err

            if allowed_roles and user.role not in allowed_roles:
                return error_response(
                    "You do not have permission to access this resource.", 403
                )

            g.current_user = user
            return fn(*args, **kwargs)

        return wrapper

    return decorator
