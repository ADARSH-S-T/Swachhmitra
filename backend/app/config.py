import os
import re
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _get_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _parse_cors_origins() -> list[str]:
    return [
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if origin.strip()
    ]


# Matches private RFC 1918 LAN IPv4 addresses and localhost on the Vite frontend port
_LAN_ORIGIN_REGEX = re.compile(
    r"^https?://(localhost|127\.0\.0\.1|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})(:\d+)?$"
)


class Config:
    """Base application configuration loaded from environment variables."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-insecure-secret-change-in-env")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-insecure-jwt-secret-change-in-env")
    JWT_EXPIRES_HOURS = int(os.getenv("JWT_EXPIRES_HOURS", "24"))

    # Database configuration
    _default_db = f"sqlite:///{(BASE_DIR / 'instance' / 'evsel_waste.db').as_posix()}"
    _raw_db_url = os.getenv("DATABASE_URL", _default_db)
    if _raw_db_url.startswith("sqlite:///") and not _raw_db_url.startswith("sqlite:////"):
        # Resolve relative sqlite path inside backend/instance/
        rel_path = _raw_db_url.replace("sqlite:///", "", 1)
        if not os.path.isabs(rel_path):
            _raw_db_url = f"sqlite:///{(BASE_DIR / 'instance' / rel_path).as_posix()}"
    SQLALCHEMY_DATABASE_URI = _raw_db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Upload configuration
    _upload_dir = os.getenv("UPLOAD_FOLDER", "uploads")
    UPLOAD_FOLDER = str(Path(_upload_dir) if os.path.isabs(_upload_dir) else (BASE_DIR / _upload_dir))
    MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "10"))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
    ALLOWED_IMAGE_MIME_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}

    # CORS configuration (explicit origins by default)
    CORS_ORIGINS = _parse_cors_origins()

    # Duplicate detection & AI configuration
    DUPLICATE_DISTANCE_METERS = float(os.getenv("DUPLICATE_DISTANCE_METERS", "20"))
    DUPLICATE_MIN_IMAGE_SIMILARITY = float(os.getenv("DUPLICATE_MIN_IMAGE_SIMILARITY", "0.72"))
    DUPLICATE_EMBEDDING_SIMILARITY = float(os.getenv("DUPLICATE_EMBEDDING_SIMILARITY", "0.90"))
    AI_PROVIDER_MODE = os.getenv("AI_PROVIDER_MODE", "environmental").strip().lower()
    AI_MODEL_CLASS = os.getenv("AI_MODEL_CLASS", "").strip()
    _model_dir = os.getenv("AI_MODEL_DIR", "models/waste_env_v1")
    AI_MODEL_DIR = str(Path(_model_dir) if os.path.isabs(_model_dir) else (BASE_DIR / _model_dir))
    AI_MIN_CONFIDENCE_THRESHOLD = float(os.getenv("AI_MIN_CONFIDENCE_THRESHOLD", "0.45"))
    CRITICAL_CONFIDENCE_THRESHOLD = float(os.getenv("CRITICAL_CONFIDENCE_THRESHOLD", "0.72"))
    HIGH_CONFIDENCE_THRESHOLD = float(os.getenv("HIGH_CONFIDENCE_THRESHOLD", "0.55"))
    AI_ANALYSIS_TIMEOUT_SECONDS = float(os.getenv("AI_ANALYSIS_TIMEOUT_SECONDS", "25"))
    PERSON_PRIMARY_AREA_THRESHOLD = float(os.getenv("PERSON_PRIMARY_AREA_THRESHOLD", "0.20"))
    ENABLE_CLIP_SCREENING = _get_bool("ENABLE_CLIP_SCREENING", True)
    ENABLE_COCO_DETECTOR = _get_bool("ENABLE_COCO_DETECTOR", True)

    DEBUG = False
    TESTING = False
    RATE_LIMIT_ENABLED = _get_bool("RATE_LIMIT_ENABLED", True)
    ALLOW_INSECURE_DEFAULTS = _get_bool("ALLOW_INSECURE_DEFAULTS", False)


class DevelopmentConfig(Config):
    """Development configuration with optional debug mode and private-LAN CORS support."""

    DEBUG = _get_bool("FLASK_DEBUG", False)
    ALLOW_INSECURE_DEFAULTS = _get_bool("ALLOW_INSECURE_DEFAULTS", True)
    CORS_ORIGINS = (
        [*_parse_cors_origins(), _LAN_ORIGIN_REGEX]
        if _get_bool("ALLOW_LAN_CORS", True)
        else _parse_cors_origins()
    )


class ProductionConfig(Config):
    """Production configuration: debug disabled and only explicit CORS_ORIGINS allowed."""

    DEBUG = False
    TESTING = False
    RATE_LIMIT_ENABLED = _get_bool("RATE_LIMIT_ENABLED", True)
    ALLOW_INSECURE_DEFAULTS = _get_bool("ALLOW_INSECURE_DEFAULTS", False)
    CORS_ORIGINS = _parse_cors_origins()


class TestConfig(Config):
    """Configuration overrides for automated tests."""

    TESTING = True
    DEBUG = False
    RATE_LIMIT_ENABLED = False
    ALLOW_INSECURE_DEFAULTS = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SECRET_KEY = "test-secret-key"
    JWT_SECRET_KEY = "test-jwt-secret-key"


def get_config():
    """Return the active config class based on FLASK_ENV."""
    env = os.getenv("FLASK_ENV", "production").strip().lower()
    if env == "development":
        return DevelopmentConfig
    if env == "testing":
        return TestConfig
    return ProductionConfig
