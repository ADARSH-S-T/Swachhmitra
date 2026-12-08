import io
import shutil
import tempfile
from PIL import Image
import pytest
from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.seed import seed_development_data


@pytest.fixture()
def app():
    upload_dir = tempfile.mkdtemp(prefix="evsel_test_uploads_")

    class IsolatedTestConfig(TestConfig):
        UPLOAD_FOLDER = upload_dir
        DUPLICATE_DISTANCE_METERS = 15.0
        AI_PROVIDER_MODE = "unavailable"

    flask_app = create_app(IsolatedTestConfig)
    with flask_app.app_context():
        seed_development_data()
        yield flask_app
        db.session.remove()
        db.drop_all()

    shutil.rmtree(upload_dir, ignore_errors=True)


@pytest.fixture()
def client(app):
    return app.test_client()


def make_png_bytes(color=(20, 130, 50), size=(48, 48)) -> io.BytesIO:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    buf.seek(0)
    return buf


def auth_headers(client, email: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    token = resp.get_json()["token"]
    return {"Authorization": f"Bearer {token}"}
