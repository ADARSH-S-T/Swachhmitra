from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
from PIL import Image, ImageDraw
import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models import AuditLog, WasteReport
from app.seed import seed_development_data
from app.services import vision_pipeline
from app.services.priority_service import determine_priority_and_verification, get_priority_settings
from conftest import auth_headers


def _make_patterned_image(seed_val=1, size=(128, 128), fmt="JPEG") -> io.BytesIO:
    bg_options = [(20, 40, 80), (190, 170, 120), (35, 110, 45), (140, 45, 95), (70, 70, 75)]
    bg = bg_options[seed_val % len(bg_options)]
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    mode = seed_val % 4
    if mode == 0:
        for i in range(0, size[0], 16):
            draw.line([(i, 0), (size[0] - i, size[1])], fill=(240, 210, 40), width=4)
    elif mode == 1:
        for x in range(8, size[0] - 16, 28):
            for y in range(8, size[1] - 16, 28):
                draw.rectangle([x, y, x + 16, y + 16], fill=(220, 70, 40))
    elif mode == 2:
        draw.ellipse([16, 16, 112, 112], fill=(40, 200, 220))
        draw.rectangle([40, 40, 88, 88], fill=(20, 30, 40))
    else:
        draw.polygon([(10, 120), (64, 12), (118, 120)], fill=(235, 235, 240))
        draw.rectangle([50, 70, 110, 110], fill=(180, 40, 200))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    buf.seek(0)
    return buf


def _make_resized_copy(seed_val=1, new_size=(64, 64)) -> io.BytesIO:
    orig = Image.open(_make_patterned_image(seed_val=seed_val, size=(128, 128), fmt="PNG"))
    resized = orig.resize(new_size, Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    resized.save(buf, format="JPEG", quality=85)
    buf.seek(0)
    return buf


def _make_shifted_angle_copy(seed_val=1) -> io.BytesIO:
    orig = Image.open(_make_patterned_image(seed_val=seed_val, size=(128, 128), fmt="PNG"))
    cropped = orig.crop((6, 6, 122, 122)).resize((128, 128))
    buf = io.BytesIO()
    cropped.save(buf, format="JPEG", quality=90)
    buf.seek(0)
    return buf


def _mock_pipeline_factory(override: dict):
    def _fake_analyze(**_kwargs):
        base = {
            "ai_status": "completed",
            "ai_is_placeholder": False,
            "model_name": "environmental-mobilenet_v3_small",
            "model_version": "waste_env_v1.0.0",
            "dataset_version": "waste_env_ds_v1",
            "category": "Mixed Garbage",
            "fill_level": "Environmental Waste Detected",
            "confidence": 0.88,
            "hazard_classification": "No acute hazard detected",
            "living_being_status": "No living person or animal detected as primary subject",
            "location_validation_status": "public_roadside",
            "is_uncertain_hazard": False,
            "is_possible_carcass": False,
            "rejected": False,
            "rejection_reason": None,
            "explanation": "Classified as Mixed Garbage.",
            "error": None,
        }
        base.update(override)
        return base

    return _fake_analyze


@pytest.fixture()
def env_app(tmp_path):
    db_file = (tmp_path / "test_env.db").as_posix()

    class EnvTestConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_file}"
        UPLOAD_FOLDER = str(tmp_path / "uploads")
        AI_PROVIDER_MODE = "environmental"
        AI_MODEL_DIR = str(tmp_path / "model")
        DUPLICATE_DISTANCE_METERS = 20.0
        DUPLICATE_MIN_IMAGE_SIMILARITY = 0.72
        DUPLICATE_EMBEDDING_SIMILARITY = 0.90

    flask_app = create_app(EnvTestConfig)
    with flask_app.app_context():
        seed_development_data()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def env_client(env_app):
    return env_app.test_client()


def test_1_to_4_valid_waste_and_bin_conditions(env_client, monkeypatch):
    # 1. Valid public waste image
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({"category": "Plastic Waste", "confidence": 0.91}),
    )
    v = env_client.post(
        "/api/public/reports/validate",
        data={"photo": (_make_patterned_image(1), "w.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert v.status_code == 200
    assert v.get_json()["eligibility_status"] == "eligible"

    s = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(1), "w.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert s.status_code == 201
    assert s.get_json()["report"]["priority"] == "NORMAL"

    # 2. Empty dustbin
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({"category": "Not Full Bin", "fill_level": "Not Full", "confidence": 0.85}),
    )
    r_empty = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(2), "empty.jpg", "image/jpeg"), "latitude": "12.9726", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_empty.status_code == 201
    assert r_empty.get_json()["report"]["ai_analysis"]["fill_level"] == "Not Full"

    # 3. Half-full dustbin
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({"category": "Almost Full Bin", "fill_level": "Almost Full", "confidence": 0.80}),
    )
    r_half = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(3), "half.jpg", "image/jpeg"), "latitude": "12.9736", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_half.status_code == 201

    # 4. Overflowing dustbin -> MEDIUM priority
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({"category": "Overflowing Public Dustbin", "fill_level": "Full/Overflowing", "confidence": 0.93}),
    )
    r_over = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(4), "over.jpg", "image/jpeg"), "latitude": "12.9746", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_over.status_code == 201
    assert r_over.get_json()["report"]["priority"] == "MEDIUM"


def test_5_to_10_and_28_duplicate_scenarios(env_client, monkeypatch):
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({"category": "Overflowing Public Dustbin", "confidence": 0.9}),
    )

    # Original report
    r1 = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(10), "orig.jpg", "image/jpeg"), "latitude": "12.971600", "longitude": "77.594600"},
        content_type="multipart/form-data",
    )
    assert r1.status_code == 201
    orig_id = r1.get_json()["report"]["public_id"]

    # 5. Exact duplicate image (different filename, same coords) -> 409 blocked
    r_exact = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(10), "copy.jpg", "image/jpeg"), "latitude": "12.971600", "longitude": "77.594600"},
        content_type="multipart/form-data",
    )
    assert r_exact.status_code == 409
    assert r_exact.get_json()["existing_report"]["public_id"] == orig_id

    # 6. Resized duplicate image within 20m -> detected
    v_res = env_client.post(
        "/api/public/reports/validate",
        data={"photo": (_make_resized_copy(10), "resized.jpg", "image/jpeg"), "latitude": "12.971640", "longitude": "77.594620"},
        content_type="multipart/form-data",
    )
    assert v_res.status_code == 200
    assert v_res.get_json()["duplicate"]["is_duplicate"] is True

    # 7 & 8. Similar image from slightly shifted angle by another user within 20m -> detected + overrideable
    v_ang = env_client.post(
        "/api/public/reports/validate",
        data={"photo": (_make_shifted_angle_copy(10), "angle.jpg", "image/jpeg"), "latitude": "12.971650", "longitude": "77.594630"},
        content_type="multipart/form-data",
    )
    assert v_ang.get_json()["duplicate"]["is_duplicate"] is True
    assert v_ang.get_json()["duplicate"]["allow_override"] is True

    # 9. Different waste photographed within 20m -> allowed!
    r_diff = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(99), "different_pile.jpg", "image/jpeg"), "latitude": "12.971650", "longitude": "77.594630"},
        content_type="multipart/form-data",
    )
    assert r_diff.status_code == 201
    assert r_diff.get_json()["report"]["duplicate_status"] == "nearby_distinct_allowed"

    # 10a. Exact same image >20m away (~150m) -> exact hash still caught!
    r_far_exact = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(10), "far_exact.jpg", "image/jpeg"), "latitude": "12.973000", "longitude": "77.594600"},
        content_type="multipart/form-data",
    )
    assert r_far_exact.status_code == 409

    # 10b. Resized/different-angle capture >20m away -> allowed as separate location!
    r_far_resized = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_resized_copy(10), "far_other_bin.jpg", "image/jpeg"), "latitude": "12.973500", "longitude": "77.594600"},
        content_type="multipart/form-data",
    )
    assert r_far_resized.status_code == 201

    # 28. Report submission after an existing report is resolved -> allowed!
    rep_db = WasteReport.query.filter_by(public_id=orig_id).first()
    rep_db.status = "collected"
    db.session.commit()

    r_after_resolved = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(10), "returned.jpg", "image/jpeg"), "latitude": "12.971600", "longitude": "77.594600"},
        content_type="multipart/form-data",
    )
    assert r_after_resolved.status_code == 201
    assert r_after_resolved.get_json()["report"]["duplicate_status"] == "resolved_nearby_new_incident"


def test_11_to_19_living_beings_hazards_and_location_rules(env_app, env_client, monkeypatch):
    upload_dir = Path(env_app.config["UPLOAD_FOLDER"])

    # 11. Living person as primary subject -> 422 rejected, image NOT retained
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({
            "category": "Living Person Detected",
            "living_being_status": "Living person detected as primary subject",
            "rejected": True,
            "rejection_reason": "Images primarily showing a living person are not accepted.",
        }),
    )
    before_files = list(upload_dir.rglob("*"))
    r_person = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(20), "person.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_person.status_code == 422
    assert list(upload_dir.rglob("*")) == before_files

    # 12. Partially visible background person with clear waste -> allowed
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({
            "category": "Overflowing Public Dustbin",
            "living_being_status": "Minor background person detected; waste independently identified",
            "rejected": False,
        }),
    )
    r_bg = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(21), "bg_person.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_bg.status_code == 201

    # 13. Living animal beside waste as primary subject -> 422 rejected
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({
            "category": "Living Animal Detected",
            "living_being_status": "Living animal detected",
            "rejected": True,
            "rejection_reason": "Images primarily showing living animals are not accepted.",
        }),
    )
    r_anim = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(22), "dog.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_anim.status_code == 422

    # 14 & 15. Suspected dead animal / uncertain animal status -> HIGH priority, manual verification
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({
            "category": "Possible animal carcass — manual verification required",
            "hazard_classification": "Possible biological hazard — manual verification required",
            "living_being_status": "Possible animal carcass — manual verification required",
            "is_possible_carcass": True,
            "is_uncertain_hazard": True,
            "confidence": 0.61,
            "rejected": False,
        }),
    )
    r_carcass = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(23), "carcass.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_carcass.status_code == 201
    carc = r_carcass.get_json()["report"]
    assert carc["priority"] == "HIGH"
    assert carc["verification_status"] == "pending_human_verification"

    # 16. Visible smoke or vapor -> CRITICAL, urgent_verification_required, no false toxic gas claim
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({
            "category": "Potential hazardous material — verification required (visible smoke/vapor/spill)",
            "hazard_classification": "Potential hazardous material — verification required (cannot confirm toxic gas by camera alone)",
            "is_uncertain_hazard": True,
            "confidence": 0.65,
            "rejected": False,
        }),
    )
    r_smoke = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(24), "smoke.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_smoke.status_code == 201
    smk = r_smoke.get_json()["report"]
    assert smk["priority"] == "CRITICAL"
    assert smk["verification_status"] == "urgent_verification_required"

    # 17. Confirmed high-confidence chemical spill -> CRITICAL priority
    settings = get_priority_settings()
    prio, sev, elig, verif = determine_priority_and_verification(
        category="Potential hazardous material — chemical spill",
        hazard_classification="Confirmed visual chemical spill",
        confidence=0.88,
        settings=settings,
        is_uncertain_hazard=False,
    )
    assert prio == "CRITICAL" and sev == "Critical" and elig == "eligible" and verif == "verified"

    # 18. Private indoor household dustbin -> 422 rejected, not saved
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({
            "category": "Private Household Waste",
            "location_validation_status": "private_rejected",
            "rejected": True,
            "rejection_reason": "Private indoor household waste detected.",
        }),
    )
    r_priv = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(25), "bedroom_bin.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_priv.status_code == 422

    # 19. Public indoor waste location -> allowed with location_verification_required
    monkeypatch.setattr(
        "app.services.ai_service.analyze_environmental_image",
        _mock_pipeline_factory({
            "category": "Mixed Garbage",
            "location_validation_status": "location_verification_required",
            "rejected": False,
        }),
    )
    r_pub_in = env_client.post(
        "/api/public/reports",
        data={"photo": (_make_patterned_image(26), "station_hall.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert r_pub_in.status_code == 201
    assert r_pub_in.get_json()["report"]["location_validation_status"] == "location_verification_required"


def test_20_to_27_gps_corruption_model_errors_and_race_condition(env_app, env_client, tmp_path):
    # 20 & 21. GPS permission denied / unavailable (missing or invalid coords rejected)
    r_no_gps = env_client.post(
        "/api/public/reports/validate",
        data={"photo": (_make_patterned_image(30), "x.jpg", "image/jpeg")},
        content_type="multipart/form-data",
    )
    assert r_no_gps.status_code == 400

    # 22. Corrupted image
    r_corrupt = env_client.post(
        "/api/public/reports/validate",
        data={"photo": (io.BytesIO(b"\xff\xd8\xff\xe0corrupt_truncated"), "bad.jpg", "image/jpeg"), "latitude": "12.97", "longitude": "77.59"},
        content_type="multipart/form-data",
    )
    assert r_corrupt.status_code == 400

    # 23. Unsupported image format (.txt)
    r_unsup = env_client.post(
        "/api/public/reports/validate",
        data={"photo": (io.BytesIO(b"hello"), "notes.txt", "text/plain"), "latitude": "12.97", "longitude": "77.59"},
        content_type="multipart/form-data",
    )
    assert r_unsup.status_code == 400

    # 24. Model unavailable -> explicit unavailable message & 503 when require_ai_verified=true
    env_app.config["AI_PROVIDER_MODE"] = "unavailable"
    v_unavail = env_client.post(
        "/api/public/reports/validate",
        data={"photo": (_make_patterned_image(31), "u.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert v_unavail.status_code == 200
    assert v_unavail.get_json()["ai_analysis"]["status"] == "unavailable"
    assert "AI model unavailable" in v_unavail.get_json()["explanation"]

    s_unavail = env_client.post(
        "/api/public/reports",
        data={
            "photo": (_make_patterned_image(31), "u.jpg", "image/jpeg"),
            "latitude": "12.9716",
            "longitude": "77.5946",
            "require_ai_verified": "true",
        },
        content_type="multipart/form-data",
    )
    assert s_unavail.status_code == 503

    # 25. Model loading failure (corrupt model.pt) -> logs & returns failed without crashing
    bad_model_dir = tmp_path / "corrupt_model"
    bad_model_dir.mkdir()
    (bad_model_dir / "model.pt").write_bytes(b"not a torch checkpoint")
    (bad_model_dir / "class_mapping.json").write_text("{}", encoding="utf-8")
    (bad_model_dir / "preprocessing_config.json").write_text('{"image_size":224}', encoding="utf-8")
    env_app.config["AI_PROVIDER_MODE"] = "environmental"
    env_app.config["AI_MODEL_DIR"] = str(bad_model_dir)
    v_load_err = env_client.post(
        "/api/public/reports/validate",
        data={"photo": (_make_patterned_image(32), "m.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert v_load_err.status_code == 200
    assert v_load_err.get_json()["ai_analysis"]["status"] == "failed"

    # 26. Low-confidence AI prediction -> Unable to Assess, pending_human_verification
    import torch
    from ml.modeling import IMAGENET_MEAN, IMAGENET_STD, build_classifier_model
    from ml.prepare_env_dataset import ENV_CLASSES

    low_dir = tmp_path / "low_conf_model"
    low_dir.mkdir()
    m = build_classifier_model("mobilenet_v3_small", num_classes=len(ENV_CLASSES), pretrained=False)
    torch.save({"backbone": "mobilenet_v3_small", "num_classes": len(ENV_CLASSES), "state_dict": m.state_dict()}, low_dir / "model.pt")
    (low_dir / "class_mapping.json").write_text(
        json.dumps({"index_to_label": {str(i): c for i, c in enumerate(ENV_CLASSES)}}),
        encoding="utf-8",
    )
    (low_dir / "preprocessing_config.json").write_text(
        json.dumps({"image_size": 224, "mean": IMAGENET_MEAN, "std": IMAGENET_STD, "confidence_threshold": 0.99}),
        encoding="utf-8",
    )
    env_app.config["AI_MODEL_DIR"] = str(low_dir)
    env_app.config["AI_MIN_CONFIDENCE_THRESHOLD"] = 0.99
    env_app.config["ENABLE_COCO_DETECTOR"] = False
    env_app.config["ENABLE_CLIP_SCREENING"] = False

    v_low = env_client.post(
        "/api/public/reports/validate",
        data={"photo": (_make_patterned_image(33), "low.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
        content_type="multipart/form-data",
    )
    assert v_low.status_code == 200
    assert v_low.get_json()["ai_analysis"]["fill_level"] == "Unable to Assess"
    assert v_low.get_json()["verification_status"] == "pending_human_verification"

    # 27. Duplicate submission race condition -> only one report created!
    env_app.config["AI_PROVIDER_MODE"] = "placeholder"
    img_bytes = _make_patterned_image(44).getvalue()

    def _submit_concurrent():
        with env_app.test_client() as tc:
            return tc.post(
                "/api/public/reports",
                data={"photo": (io.BytesIO(img_bytes), "race.jpg", "image/jpeg"), "latitude": "12.9716", "longitude": "77.5946"},
                content_type="multipart/form-data",
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(list(pool.map(lambda _: _submit_concurrent(), range(2))))
    assert statuses == [201, 409]
    assert AuditLog.query.filter_by(action="DUPLICATE_ATTEMPT_BLOCKED").count() >= 1


def test_admin_priority_threshold_configuration(env_client):
    admin_hdrs = auth_headers(env_client, "admin@example.local", "AdminPass!123")
    res = env_client.put(
        "/api/admin/priority-settings",
        json={"critical_confidence_threshold": 0.82},
        headers=admin_hdrs,
    )
    assert res.status_code == 200
    assert res.get_json()["settings"]["critical_confidence_threshold"] == 0.82
