from flask import Blueprint, g, jsonify, request
from ..auth import create_access_token, require_auth
from ..extensions import db
from ..models import User
from ..services.audit_service import record_audit_log
from ..utils.rate_limiter import rate_limit
from ..utils.validators import error_response

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.post("/login")
@rate_limit("auth_login", max_requests=20, window_seconds=60)
def login():
    """Authenticate any account type (admin, sub_office, collector, citizen) with email and password."""
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return error_response("Email and password are required.", 400)

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        return error_response("Invalid email or password.", 401)

    if not user.is_active:
        return error_response("This account has been deactivated. Contact an administrator.", 403)

    if not user.role or user.role not in User.VALID_ROLES:
        return error_response(
            "Your account has no assigned role. Please contact an administrator.", 403
        )

    token = create_access_token(user)
    return jsonify({"token": token, "user": user.to_dict()})


@auth_bp.post("/register")
@rate_limit("auth_register", max_requests=10, window_seconds=60)
def register_citizen():
    """Public self-registration endpoint strictly restricted to Citizen accounts."""
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    phone = (data.get("phone") or "").strip() or None

    requested_role = (data.get("role") or "citizen").strip().lower()
    if requested_role != "citizen" or data.get("sub_office_id") or data.get("is_super_admin"):
        return error_response(
            "Public self-registration is restricted to Citizen accounts only.", 403
        )

    if not name or not email or not password:
        return error_response("Name, email, and password are required.", 400)
    if len(password) < 8:
        return error_response("Password must be at least 8 characters long.", 400)
    if User.query.filter_by(email=email).first():
        return error_response("An account with this email already exists.", 409)

    citizen = User(
        name=name,
        email=email,
        role="citizen",
        is_super_admin=False,
        phone=phone,
        sub_office_id=None,
    )
    citizen.set_password(password)
    db.session.add(citizen)
    db.session.flush()

    record_audit_log(
        action="CITIZEN_REGISTER",
        entity_type="User",
        entity_id=citizen.id,
        user_id=citizen.id,
        details={"email": citizen.email, "role": "citizen"},
    )
    db.session.commit()

    token = create_access_token(citizen)
    return jsonify({"token": token, "user": citizen.to_dict()}), 201


@auth_bp.get("/me")
@require_auth()
def get_current_user():
    """Return the currently authenticated user's profile."""
    return jsonify({"user": g.current_user.to_dict()})
