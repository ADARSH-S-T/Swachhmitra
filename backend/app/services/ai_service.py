from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
import importlib
import json
from pathlib import Path
import threading
from PIL import Image, UnidentifiedImageError
from flask import current_app
from ..models import WasteReport, utc_now
from .priority_service import determine_priority_and_verification, get_priority_settings
from .storage_service import resolve_safe_upload_path
from .vision_pipeline import analyze_environmental_image


@dataclass
class AIAnalysisResult:
    """Structured output returned by a waste image analyzer."""

    status: str  # 'unavailable' | 'pending' | 'completed' | 'failed'
    is_placeholder: bool = False
    model_name: str | None = None
    model_version: str | None = None
    dataset_version: str | None = None
    fill_level: str | None = None
    category: str | None = None
    confidence: float | None = None
    severity: str | None = None
    priority: str = "NORMAL"
    hazard_classification: str | None = None
    living_being_status: str | None = None
    location_validation_status: str = "location_verification_required"
    eligibility_status: str = "eligible"
    verification_status: str = "unverified"
    explanation: str | None = None
    summary: str | None = None
    error: str | None = None


class BaseWasteImageAnalyzer(ABC):
    """Interface for pluggable computer-vision models."""

    @abstractmethod
    def analyze(self, image_path: Path) -> AIAnalysisResult:
        """Analyze a waste image and return structured results."""


class UnavailableAnalyzer(BaseWasteImageAnalyzer):
    """Default fallback analyzer when no trained CV model is configured."""

    def analyze(self, image_path: Path) -> AIAnalysisResult:
        return AIAnalysisResult(
            status="unavailable",
            is_placeholder=False,
            eligibility_status="rejected",
            verification_status="unverified",
            explanation="AI model unavailable. Report analysis cannot be completed.",
            summary="AI model unavailable. Report analysis cannot be completed.",
            error="AI model unavailable. Report analysis cannot be completed.",
        )


class PlaceholderDemoAnalyzer(BaseWasteImageAnalyzer):
    """Explicitly labeled demo stub; never fabricates confidence scores or percentages."""

    def analyze(self, image_path: Path) -> AIAnalysisResult:
        return AIAnalysisResult(
            status="completed",
            is_placeholder=True,
            model_name="placeholder-demo-stub",
            fill_level="Unknown (Demo Placeholder)",
            category="Unclassified (Demo Placeholder)",
            confidence=None,
            severity="Normal",
            priority="NORMAL",
            hazard_classification="Demo placeholder only",
            living_being_status="Not evaluated (Demo Placeholder)",
            location_validation_status="location_verification_required",
            eligibility_status="pending_verification",
            verification_status="pending_human_verification",
            explanation=(
                "Demo placeholder only: no trained vision model is active. "
                "Do not treat placeholder output as real AI."
            ),
            summary="Demo placeholder only: no trained vision model is active.",
            error=None,
        )


_MODEL_CACHE_LOCK = threading.Lock()
_MODEL_CACHE: dict[str, tuple[float, dict]] = {}


class TrainedBinFillAnalyzer(BaseWasteImageAnalyzer):
    """Single-model inference wrapper for locally trained PyTorch classifiers."""

    def __init__(self, model_dir: str | Path):
        self.model_dir = Path(model_dir)

    def _load_bundle(self):
        model_file = self.model_dir / "model.pt"
        mapping_file = self.model_dir / "class_mapping.json"
        preproc_file = self.model_dir / "preprocessing_config.json"

        if not (model_file.is_file() and mapping_file.is_file() and preproc_file.is_file()):
            return None

        mtime = model_file.stat().st_mtime
        cache_key = str(self.model_dir.resolve())

        with _MODEL_CACHE_LOCK:
            cached = _MODEL_CACHE.get(cache_key)
            if cached and cached[0] == mtime:
                return cached[1]

            import torch
            from ml.modeling import build_classifier_model, build_eval_transform

            mapping = json.loads(mapping_file.read_text(encoding="utf-8"))
            preproc = json.loads(preproc_file.read_text(encoding="utf-8"))
            checkpoint = torch.load(model_file, map_location="cpu", weights_only=True)
            backbone = checkpoint["backbone"]
            num_classes = int(checkpoint["num_classes"])
            model = build_classifier_model(
                backbone=backbone, num_classes=num_classes, pretrained=False
            )
            model.load_state_dict(checkpoint["state_dict"])
            model.eval()

            bundle = {
                "model": model,
                "backbone": backbone,
                "model_version": checkpoint.get("model_version", "v1"),
                "dataset_version": checkpoint.get("dataset_version", "unknown"),
                "index_to_label": {int(k): v for k, v in mapping["index_to_label"].items()},
                "preproc": preproc,
                "transform": build_eval_transform(
                    image_size=int(preproc["image_size"]),
                    mean=preproc.get("mean"),
                    std=preproc.get("std"),
                ),
            }
            _MODEL_CACHE[cache_key] = (mtime, bundle)
            return bundle

    def analyze(self, image_path: Path) -> AIAnalysisResult:
        bundle = self._load_bundle()
        if bundle is None:
            return AIAnalysisResult(
                status="unavailable",
                is_placeholder=False,
                eligibility_status="rejected",
                verification_status="unverified",
                explanation="AI model unavailable. Report analysis cannot be completed.",
                error=f"Trained model artifacts not found in '{self.model_dir}'.",
            )

        import torch
        from ml.modeling import check_image_assessability

        preproc = bundle["preproc"]
        model_label = f"trained-{bundle['backbone']}"

        try:
            with Image.open(image_path) as img:
                rgb_img = img.convert("RGB")
                assessable, reason = check_image_assessability(
                    rgb_img,
                    min_dimension=int(preproc.get("min_dimension", 64)),
                    min_luma_std=float(preproc.get("min_luma_std", 8.0)),
                    min_luma_mean=float(preproc.get("min_luma_mean", 8.0)),
                    max_luma_mean=float(preproc.get("max_luma_mean", 248.0)),
                )
                if not assessable:
                    return AIAnalysisResult(
                        status="completed",
                        is_placeholder=False,
                        model_name=model_label,
                        model_version=bundle["model_version"],
                        dataset_version=bundle["dataset_version"],
                        fill_level="Unable to Assess",
                        category="Unable to Assess",
                        severity="Normal",
                        priority="NORMAL",
                        eligibility_status="rejected",
                        verification_status="rejected",
                        explanation=reason,
                        summary=reason,
                    )
                tensor = bundle["transform"](rgb_img).unsqueeze(0)
        except (UnidentifiedImageError, OSError):
            return AIAnalysisResult(
                status="completed",
                is_placeholder=False,
                model_name=model_label,
                fill_level="Unable to Assess",
                category="Unable to Assess",
                eligibility_status="rejected",
                verification_status="rejected",
                explanation="Image file could not be decoded for assessment.",
                summary="Image file could not be decoded for assessment.",
            )

        with torch.no_grad():
            probs = torch.softmax(bundle["model"](tensor), dim=1)[0]
            top_prob, top_idx = torch.max(probs, dim=0)

        confidence = round(float(top_prob.item()), 4)
        threshold = float(preproc.get("confidence_threshold", 0.45))
        predicted_label = bundle["index_to_label"].get(int(top_idx.item()), "Unable to Assess")

        if confidence < threshold or predicted_label == "Unable to Assess":
            summary = f"Low confidence ({confidence:.1%} < {threshold:.0%} threshold); marked as Unable to Assess."
            return AIAnalysisResult(
                status="completed",
                is_placeholder=False,
                model_name=model_label,
                model_version=bundle["model_version"],
                dataset_version=bundle["dataset_version"],
                fill_level="Unable to Assess",
                category="Unable to Assess",
                confidence=confidence,
                severity="Normal",
                priority="NORMAL",
                eligibility_status="pending_verification",
                verification_status="pending_human_verification",
                explanation=summary,
                summary=summary,
            )

        settings = get_priority_settings()
        priority, severity, eligibility, verification = determine_priority_and_verification(
            category=predicted_label,
            hazard_classification="No acute hazard detected",
            confidence=confidence,
            settings=settings,
        )
        return AIAnalysisResult(
            status="completed",
            is_placeholder=False,
            model_name=model_label,
            model_version=bundle["model_version"],
            dataset_version=bundle["dataset_version"],
            fill_level=predicted_label,
            category=predicted_label,
            confidence=confidence,
            severity=severity,
            priority=priority,
            hazard_classification="No acute hazard detected",
            living_being_status="Not screened (single-classifier mode)",
            eligibility_status=eligibility,
            verification_status=verification,
            explanation=f"Trained model ({bundle['backbone']}): {predicted_label} (confidence: {confidence:.1%}).",
            summary=f"Trained model ({bundle['backbone']}): {predicted_label} (confidence: {confidence:.1%}).",
        )


class EnvironmentalVisionAnalyzer(BaseWasteImageAnalyzer):
    """Full multi-stage environmental analyzer (trained classifier + COCO + CLIP + priority rules)."""

    def __init__(
        self,
        model_dir: str | Path,
        settings: dict | None = None,
        enable_coco: bool = True,
        enable_clip: bool = True,
    ):
        self.model_dir = Path(model_dir)
        self.settings = settings
        self.enable_coco = enable_coco
        self.enable_clip = enable_clip

    def analyze(self, image_path: Path) -> AIAnalysisResult:
        settings = self.settings or get_priority_settings()
        raw = analyze_environmental_image(
            image_path=image_path,
            model_dir=self.model_dir,
            settings=settings,
            enable_coco=self.enable_coco,
            enable_clip=self.enable_clip,
        )

        if raw["ai_status"] in ("unavailable", "failed"):
            return AIAnalysisResult(
                status=raw["ai_status"],
                is_placeholder=False,
                model_name=raw.get("model_name"),
                model_version=raw.get("model_version"),
                dataset_version=raw.get("dataset_version"),
                eligibility_status="rejected",
                verification_status="unverified",
                explanation=raw.get("explanation") or "AI model unavailable. Report analysis cannot be completed.",
                summary=raw.get("explanation"),
                error=raw.get("error"),
            )

        if raw.get("rejected"):
            return AIAnalysisResult(
                status="completed",
                is_placeholder=False,
                model_name=raw.get("model_name"),
                model_version=raw.get("model_version"),
                dataset_version=raw.get("dataset_version"),
                fill_level=raw.get("fill_level"),
                category=raw.get("category"),
                confidence=raw.get("confidence"),
                severity="Normal",
                priority="NORMAL",
                hazard_classification=raw.get("hazard_classification") or "None",
                living_being_status=raw.get("living_being_status") or "Rejected",
                location_validation_status=raw.get("location_validation_status") or "location_verification_required",
                eligibility_status="rejected",
                verification_status="rejected",
                explanation=raw.get("rejection_reason") or raw.get("explanation"),
                summary=raw.get("explanation"),
                error=None,
            )

        priority, severity, eligibility, verification = determine_priority_and_verification(
            category=raw.get("category") or "",
            hazard_classification=raw.get("hazard_classification") or "",
            confidence=raw.get("confidence"),
            settings=settings,
            is_uncertain_hazard=bool(raw.get("is_uncertain_hazard", False)),
            is_possible_carcass=bool(raw.get("is_possible_carcass", False)),
        )

        return AIAnalysisResult(
            status="completed",
            is_placeholder=False,
            model_name=raw.get("model_name"),
            model_version=raw.get("model_version"),
            dataset_version=raw.get("dataset_version"),
            fill_level=raw.get("fill_level"),
            category=raw.get("category"),
            confidence=raw.get("confidence"),
            severity=severity,
            priority=priority,
            hazard_classification=raw.get("hazard_classification"),
            living_being_status=raw.get("living_being_status"),
            location_validation_status=raw.get("location_validation_status") or "location_verification_required",
            eligibility_status=eligibility,
            verification_status=verification,
            explanation=raw.get("explanation"),
            summary=raw.get("explanation"),
            error=None,
        )


def get_configured_analyzer() -> BaseWasteImageAnalyzer:
    """Instantiate the configured AI analyzer based on AI_PROVIDER_MODE."""
    mode = (current_app.config.get("AI_PROVIDER_MODE") or "environmental").strip().lower()

    if mode == "unavailable":
        return UnavailableAnalyzer()

    if mode == "placeholder":
        return PlaceholderDemoAnalyzer()

    if mode == "trained":
        return TrainedBinFillAnalyzer(current_app.config["AI_MODEL_DIR"])

    if mode == "environmental":
        return EnvironmentalVisionAnalyzer(
            current_app.config["AI_MODEL_DIR"],
            settings=get_priority_settings(),
            enable_coco=bool(current_app.config.get("ENABLE_COCO_DETECTOR", True)),
            enable_clip=bool(current_app.config.get("ENABLE_CLIP_SCREENING", True)),
        )

    if mode == "custom":
        class_path = current_app.config.get("AI_MODEL_CLASS")
        if not class_path or "." not in class_path:
            raise RuntimeError("AI_PROVIDER_MODE='custom' requires AI_MODEL_CLASS='module.ClassName'.")
        module_name, class_name = class_path.rsplit(".", 1)
        module = importlib.import_module(module_name)
        analyzer_cls = getattr(module, class_name)
        instance = analyzer_cls()
        if not isinstance(instance, BaseWasteImageAnalyzer):
            raise RuntimeError("Custom analyzer must inherit from BaseWasteImageAnalyzer.")
        return instance

    raise RuntimeError(f"Unsupported AI_PROVIDER_MODE '{mode}'.")


def _run_with_timeout(fn, timeout_seconds: float, *args, **kwargs):
    """Run an AI call with a bounded timeout so slow/hung inference never freezes requests."""
    if timeout_seconds <= 0:
        return fn(*args, **kwargs)
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(fn, *args, **kwargs)
    try:
        return future.result(timeout=timeout_seconds)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def analyze_image_path_for_validation(image_path: Path) -> AIAnalysisResult:
    """Run configured analyzer safely for pre-submission validation or report processing."""
    timeout_seconds = float(current_app.config.get("AI_ANALYSIS_TIMEOUT_SECONDS", 25.0))
    try:
        analyzer = get_configured_analyzer()
        return _run_with_timeout(analyzer.analyze, timeout_seconds, image_path)
    except FuturesTimeoutError:
        current_app.logger.warning("AI waste analysis timed out after %.1fs.", timeout_seconds)
        return AIAnalysisResult(
            status="failed",
            is_placeholder=False,
            eligibility_status="pending_verification",
            verification_status="pending_human_verification",
            explanation="AI analysis timed out. Routed for manual verification rather than freezing.",
            error=f"AI analysis timed out after {timeout_seconds:.0f}s.",
        )
    except Exception as exc:  # noqa: BLE001
        current_app.logger.exception("AI analysis failed: %s", exc)
        return AIAnalysisResult(
            status="failed",
            is_placeholder=False,
            eligibility_status="rejected",
            verification_status="unverified",
            explanation="AI model error during image analysis.",
            error=str(exc)[:250],
        )


def apply_ai_analysis(report: WasteReport, precomputed_result: AIAnalysisResult | None = None) -> AIAnalysisResult:
    """Apply AI analysis results onto a WasteReport without losing safe fallbacks."""
    if precomputed_result is not None:
        result = precomputed_result
    else:
        image_path = resolve_safe_upload_path(report.image_path) if report.image_path else None
        if image_path is None:
            result = AIAnalysisResult(
                status="failed",
                is_placeholder=False,
                eligibility_status="rejected",
                verification_status="unverified",
                explanation="Report image file could not be located for analysis.",
                error="Report image file could not be located for analysis.",
            )
        else:
            result = analyze_image_path_for_validation(image_path)

    report.ai_status = result.status
    report.ai_is_placeholder = result.is_placeholder
    report.ai_model_name = result.model_name
    report.ai_model_version = result.model_version
    report.ai_dataset_version = result.dataset_version
    report.ai_fill_level = result.fill_level
    report.ai_category = result.category
    report.ai_confidence = result.confidence
    report.ai_severity = result.severity
    report.priority = result.priority
    report.ai_hazard_classification = result.hazard_classification
    report.ai_living_being_status = result.living_being_status
    report.location_validation_status = result.location_validation_status
    report.eligibility_status = result.eligibility_status
    report.verification_status = result.verification_status
    report.ai_explanation = result.explanation
    report.ai_summary = result.summary
    report.ai_error = result.error
    report.ai_analyzed_at = utc_now()
    return result
