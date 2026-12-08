import logging
import os
from pathlib import Path
from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge
from .config import get_config
from .extensions import db
from .utils.validators import error_response


def create_app(config_class=None) -> Flask:
    """Create and configure the Flask application instance."""
    if config_class is None:
        config_class = get_config()
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Guard against deploying production with unchanged placeholder secrets
    insecure_secrets = {
        "dev-insecure-secret-change-in-env",
        "dev-insecure-jwt-secret-change-in-env",
        "change-this-to-a-long-random-secret-key",
        "change-this-to-a-different-random-jwt-secret",
    }
    if not app.config.get("TESTING") and not app.config.get("DEBUG") and not app.config.get("ALLOW_INSECURE_DEFAULTS"):
        is_insecure = (
            app.config.get("SECRET_KEY") in insecure_secrets
            or app.config.get("JWT_SECRET_KEY") in insecure_secrets
            or len(str(app.config.get("SECRET_KEY") or "")) < 16
            or len(str(app.config.get("JWT_SECRET_KEY") or "")) < 16
        )
        if is_insecure:
            if os.getenv("FLASK_ENV", "").strip().lower() == "production":
                raise RuntimeError(
                    "Refusing to start in production mode with insecure default SECRET_KEY or JWT_SECRET_KEY. "
                    "Set strong random secrets (>=16 chars) in backend/.env."
                )
            logging.getLogger(__name__).warning(
                "Using default SECRET_KEY/JWT_SECRET_KEY; set strong random secrets before production deployment."
            )

    # Ensure local instance and upload directories exist
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    db_uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if db_uri.startswith("sqlite:///") and not db_uri.endswith(":memory:"):
        db_file = Path(db_uri.replace("sqlite:///", "", 1))
        db_file.parent.mkdir(parents=True, exist_ok=True)

    # Basic structured logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    db.init_app(app)
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})

    # Import models so SQLAlchemy registers metadata cleanly
    from . import models  # noqa: F401
    from .routes.admin_routes import admin_bp
    from .routes.auth_routes import auth_bp
    from .routes.citizen_routes import citizen_bp
    from .routes.collector_routes import collector_bp
    from .routes.media_routes import media_bp
    from .routes.public_routes import public_bp
    from .routes.suboffice_routes import suboffice_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(public_bp)
    app.register_blueprint(citizen_bp)
    app.register_blueprint(media_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(suboffice_bp)
    app.register_blueprint(collector_bp)

    with app.app_context():
        db.create_all()
        # Non-destructive column check for existing prototype SQLite databases
        if db.engine.dialect.name == "sqlite":
            _run_sqlite_column_migrations(db)

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(self), geolocation=(self)")
        if "/api/auth/" in (request.path or ""):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health_check():
        return jsonify(
            {
                "status": "ok",
                "service": "swachhmitra-waste-management-api",
                "ai_provider_mode": app.config["AI_PROVIDER_MODE"],
                "collection_verification_mode": "manual_review_only",
                "duplicate_distance_meters": app.config["DUPLICATE_DISTANCE_METERS"],
            }
        )

    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_err):
        max_mb = app.config.get("MAX_UPLOAD_SIZE_MB", 10)
        return error_response(f"Uploaded file exceeds maximum allowed size of {max_mb} MB.", 413)

    @app.errorhandler(404)
    def handle_not_found(_err):
        return error_response("Requested resource was not found.", 404)

    @app.errorhandler(500)
    def handle_server_error(err):
        app.logger.exception("Unhandled server error: %s", err)
        return error_response("An internal server error occurred.", 500)

    return app


def _run_sqlite_column_migrations(db_inst) -> None:
    """Apply non-destructive ALTER TABLE migrations to existing prototype SQLite databases."""
    table_migrations = {
        "users": {
            "is_super_admin": "BOOLEAN NOT NULL DEFAULT 0",
            "created_by_id": "INTEGER",
        },
        "waste_reports": {
            "citizen_id": "INTEGER",
            "location_source": "VARCHAR(30) NOT NULL DEFAULT 'gps'",
            "gps_accuracy_meters": "FLOAT",
            "manual_address": "VARCHAR(255)",
            "completed_at": "DATETIME",
            "client_captured_at": "DATETIME",
            "ai_analyzed_at": "DATETIME",
            "image_sha256": "VARCHAR(64)",
            "image_embedding": "TEXT",
            "priority": "VARCHAR(20) DEFAULT 'NORMAL'",
            "duplicate_status": "VARCHAR(40) DEFAULT 'none'",
            "duplicate_of_report_id": "VARCHAR(32)",
            "location_validation_status": "VARCHAR(50) DEFAULT 'location_verification_required'",
            "eligibility_status": "VARCHAR(40) DEFAULT 'eligible'",
            "verification_status": "VARCHAR(50) DEFAULT 'unverified'",
            "ai_model_version": "VARCHAR(64)",
            "ai_dataset_version": "VARCHAR(64)",
            "ai_confidence": "FLOAT",
            "ai_severity": "VARCHAR(30)",
            "ai_hazard_classification": "VARCHAR(120)",
            "ai_living_being_status": "VARCHAR(120)",
            "ai_explanation": "TEXT",
        },
        "collection_tasks": {
            "attempt_count": "INTEGER NOT NULL DEFAULT 0",
            "total_attempts": "INTEGER NOT NULL DEFAULT 0",
            "return_count": "INTEGER NOT NULL DEFAULT 0",
            "last_ai_outcome": "VARCHAR(40)",
            "last_ai_confidence": "FLOAT",
            "last_ai_explanation": "TEXT",
            "reviewed_by_id": "INTEGER",
            "reviewed_at": "DATETIME",
            "review_decision": "VARCHAR(40)",
            "review_reason": "TEXT",
            "started_at": "DATETIME",
            "collected_at": "DATETIME",
        },
        "task_photo_attempts": {
            "image_sha256": "VARCHAR(64)",
            "ai_predicted_class": "VARCHAR(40)",
            "ai_model_version": "VARCHAR(64)",
            "ai_is_validated": "BOOLEAN NOT NULL DEFAULT 0",
            "client_captured_at": "DATETIME",
            "ai_analyzed_at": "DATETIME",
        },
    }

    changed = False
    for table_name, columns in table_migrations.items():
        existing_cols = {
            row[1]
            for row in db_inst.session.execute(
                db_inst.text(f"PRAGMA table_info({table_name})")
            ).fetchall()
        }
        if not existing_cols:
            continue
        for col_name, col_type in columns.items():
            if col_name not in existing_cols:
                db_inst.session.execute(
                    db_inst.text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")
                )
                changed = True

    if changed:
        db_inst.session.commit()

    # Ensure at least one active admin is marked as super-admin on upgraded databases
    super_count = db_inst.session.execute(
        db_inst.text("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_super_admin = 1")
    ).scalar()
    if super_count == 0:
        db_inst.session.execute(
            db_inst.text(
                "UPDATE users SET is_super_admin = 1 "
                "WHERE id = (SELECT id FROM users WHERE role = 'admin' ORDER BY id ASC LIMIT 1)"
            )
        )
        db_inst.session.commit()
