"""Multi-stage real computer vision pipeline for environmental waste, hazards,
living-being exclusion, and public/private location validation.

Combines:
1. Trained MobileNetV3-Small waste & overflowing-bin classifier (backend/models/waste_env_v1)
2. Pretrained COCO SSDLite320 MobileNetV3 object detector (person, animals, indoor/outdoor objects)
3. Pretrained OpenAI CLIP ViT-B/32 semantic screening for hazards, smoke/vapor, carcass uncertainty,
   and private vs public scenes (explicitly labeled as verification-required for experimental categories).
"""

import json
import logging
from pathlib import Path
import threading
from PIL import Image, ImageOps, UnidentifiedImageError

from ml.modeling import build_classifier_model, build_eval_transform, check_image_assessability

logger = logging.getLogger(__name__)

_PIPELINE_LOCK = threading.Lock()
_TRAINED_BUNDLE_CACHE: dict[str, tuple[float, dict]] = {}
_COCO_DETECTOR_CACHE: dict[str, object] = {}
_CLIP_CACHE: dict[str, object] = {}

COCO_ANIMAL_LABELS = {16, 17, 18, 19, 20, 21, 22, 23, 24, 25}  # bird..giraffe
COCO_INDOOR_FURNITURE_LABELS = {62, 63, 65, 67, 70, 72, 78, 79, 80, 81, 82}  # chair,couch,bed,dining table,toilet,tv,microwave..refrigerator
COCO_OUTDOOR_PUBLIC_LABELS = {2, 3, 4, 6, 8, 10, 11, 13, 14, 15}  # bicycle,car,moto,bus,truck,traffic light,hydrant,stop sign,meter,bench

CLIP_LOCATION_PROMPTS = [
    ("public_outdoor", "a photo taken outdoors on a public street, roadside, footpath, park, or public area"),
    ("private_indoor", "a photo taken inside a private home, apartment, bedroom, kitchen, or living room"),
    ("public_indoor", "a photo taken inside a public building lobby, hallway, station, or mall"),
]

CLIP_ANIMAL_PROMPTS = [
    ("living_animal", "a living animal standing, walking, or sitting awake"),
    ("possible_carcass", "a dead animal carcass lying motionless on the ground"),
    ("no_animal", "garbage or waste with no animal"),
]

CLIP_HAZARD_PROMPTS = [
    ("ordinary_waste", "ordinary household plastic, paper, cardboard, food waste, or mixed garbage"),
    ("overflowing_bin", "an overflowing public trash bin or dumpster full of garbage"),
    ("construction_debris", "construction debris, broken concrete, bricks, or rubble dumped outdoors"),
    ("ewaste_batteries", "discarded electronic waste, broken electronics, or batteries"),
    ("biomedical_waste", "medical or biomedical waste such as syringes, bandages, or hospital waste"),
    ("chemical_container_or_oil", "chemical drums, industrial containers, or an oil spill on the ground"),
    ("chemical_spill_fumes", "a hazardous chemical spill or visible smoke, steam, or vapor fumes"),
    ("clean_no_waste", "a clean place with no garbage, no litter, and no environmental problem"),
]


def _load_trained_classifier(model_dir: Path) -> dict | None:
    model_file = model_dir / "model.pt"
    mapping_file = model_dir / "class_mapping.json"
    preproc_file = model_dir / "preprocessing_config.json"
    train_cfg_file = model_dir / "training_config.json"

    if not (model_file.is_file() and mapping_file.is_file() and preproc_file.is_file()):
        logger.error("Trained vision model artifacts missing in '%s'.", model_dir)
        return None

    mtime = model_file.stat().st_mtime
    key = str(model_dir.resolve())
    with _PIPELINE_LOCK:
        cached = _TRAINED_BUNDLE_CACHE.get(key)
        if cached and cached[0] == mtime:
            return cached[1]

        import torch

        try:
            mapping = json.loads(mapping_file.read_text(encoding="utf-8"))
            preproc = json.loads(preproc_file.read_text(encoding="utf-8"))
            train_cfg = (
                json.loads(train_cfg_file.read_text(encoding="utf-8"))
                if train_cfg_file.is_file()
                else {}
            )
            ckpt = torch.load(model_file, map_location="cpu", weights_only=True)
            backbone = ckpt["backbone"]
            num_classes = int(ckpt["num_classes"])
            model = build_classifier_model(backbone=backbone, num_classes=num_classes, pretrained=False)
            model.load_state_dict(ckpt["state_dict"])
            model.eval()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Failed to load trained vision model from '%s': %s", model_dir, exc)
            raise RuntimeError(f"Failed to load trained vision model: {exc}") from exc

        bundle = {
            "model": model,
            "backbone": backbone,
            "model_version": ckpt.get("model_version") or train_cfg.get("model_version") or "v1",
            "dataset_version": ckpt.get("dataset_version") or train_cfg.get("dataset_version") or "unknown",
            "index_to_label": {int(k): v for k, v in mapping["index_to_label"].items()},
            "preproc": preproc,
            "transform": build_eval_transform(
                image_size=int(preproc["image_size"]),
                mean=preproc.get("mean"),
                std=preproc.get("std"),
            ),
        }
        _TRAINED_BUNDLE_CACHE[key] = (mtime, bundle)
        return bundle


def _load_coco_detector():
    with _PIPELINE_LOCK:
        if "model" in _COCO_DETECTOR_CACHE:
            return _COCO_DETECTOR_CACHE["model"]
        if _COCO_DETECTOR_CACHE.get("failed"):
            return None
        try:
            from torchvision.models.detection import (
                SSDLite320_MobileNet_V3_Large_Weights,
                ssdlite320_mobilenet_v3_large,
            )

            weights = SSDLite320_MobileNet_V3_Large_Weights.DEFAULT
            detector = ssdlite320_mobilenet_v3_large(weights=weights)
            detector.eval()
            _COCO_DETECTOR_CACHE["model"] = (detector, weights.transforms())
            return _COCO_DETECTOR_CACHE["model"]
        except Exception as exc:  # noqa: BLE001
            logger.warning("COCO object detector unavailable: %s", exc)
            _COCO_DETECTOR_CACHE["failed"] = True
            return None


def _load_clip_screener():
    with _PIPELINE_LOCK:
        if "bundle" in _CLIP_CACHE:
            return _CLIP_CACHE["bundle"]
        if _CLIP_CACHE.get("failed"):
            return None
        try:
            import torch
            from transformers import CLIPModel, CLIPProcessor

            model_id = "openai/clip-vit-base-patch32"
            processor = CLIPProcessor.from_pretrained(model_id)
            model = CLIPModel.from_pretrained(model_id)
            model.eval()

            def encode_prompts(prompts_list):
                texts = [p[1] for p in prompts_list]
                inputs = processor(text=texts, return_tensors="pt", padding=True)
                with torch.no_grad():
                    feats = model.get_text_features(**inputs)
                    if not isinstance(feats, torch.Tensor):
                        feats = feats.pooler_output
                    feats = feats / feats.norm(dim=-1, keepdim=True)
                return [p[0] for p in prompts_list], feats

            bundle = {
                "model": model,
                "processor": processor,
                "location_prompts": encode_prompts(CLIP_LOCATION_PROMPTS),
                "animal_prompts": encode_prompts(CLIP_ANIMAL_PROMPTS),
                "hazard_prompts": encode_prompts(CLIP_HAZARD_PROMPTS),
            }
            _CLIP_CACHE["bundle"] = bundle
            return bundle
        except Exception as exc:  # noqa: BLE001
            logger.warning("CLIP zero-shot screener unavailable: %s", exc)
            _CLIP_CACHE["failed"] = True
            return None


def _clip_group_probs(clip_bundle, image_feat, group_key: str) -> dict[str, float]:
    import torch

    keys, text_feats = clip_bundle[group_key]
    logits = (image_feat @ text_feats.T) * 100.0
    probs = torch.softmax(logits[0], dim=0).cpu().tolist()
    return {k: float(p) for k, p in zip(keys, probs)}


def analyze_environmental_image(
    image_path: Path,
    model_dir: Path,
    settings: dict,
    enable_coco: bool = True,
    enable_clip: bool = True,
) -> dict:
    """Run full multi-stage analysis on an image path and return structured outcome."""
    import torch

    bundle = _load_trained_classifier(model_dir)
    if bundle is None:
        return {
            "ai_status": "unavailable",
            "ai_is_placeholder": False,
            "model_name": None,
            "model_version": None,
            "dataset_version": None,
            "category": None,
            "fill_level": None,
            "confidence": None,
            "hazard_classification": None,
            "living_being_status": None,
            "location_validation_status": "location_verification_required",
            "is_uncertain_hazard": False,
            "is_possible_carcass": False,
            "rejected": False,
            "rejection_reason": None,
            "explanation": "AI model unavailable. Report analysis cannot be completed.",
            "error": f"Model artifacts missing in '{model_dir}'.",
        }

    preproc = bundle["preproc"]
    model_name = f"environmental-{bundle['backbone']}"
    model_version = bundle["model_version"]
    dataset_version = bundle["dataset_version"]

    try:
        with Image.open(image_path) as img:
            rgb_img = ImageOps.exif_transpose(img).convert("RGB")
            assessable, reason = check_image_assessability(
                rgb_img,
                min_dimension=int(preproc.get("min_dimension", 64)),
                min_luma_std=float(preproc.get("min_luma_std", 8.0)),
                min_luma_mean=float(preproc.get("min_luma_mean", 8.0)),
                max_luma_mean=float(preproc.get("max_luma_mean", 248.0)),
            )
            if not assessable:
                return {
                    "ai_status": "completed",
                    "ai_is_placeholder": False,
                    "model_name": model_name,
                    "model_version": model_version,
                    "dataset_version": dataset_version,
                    "category": "Unable to Assess",
                    "fill_level": "Unable to Assess",
                    "confidence": None,
                    "hazard_classification": "None",
                    "living_being_status": "Unable to assess due to image quality",
                    "location_validation_status": "location_verification_required",
                    "is_uncertain_hazard": False,
                    "is_possible_carcass": False,
                    "rejected": True,
                    "rejection_reason": reason,
                    "explanation": reason,
                    "error": None,
                }
            cls_tensor = bundle["transform"](rgb_img).unsqueeze(0)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        return {
            "ai_status": "failed",
            "ai_is_placeholder": False,
            "model_name": model_name,
            "model_version": model_version,
            "dataset_version": dataset_version,
            "rejected": True,
            "rejection_reason": "Image file is corrupted or unreadable.",
            "explanation": "Image file is corrupted or unreadable.",
            "error": str(exc)[:200],
        }

    # 1) Fine-tuned waste classifier inference
    with torch.no_grad():
        cls_probs = torch.softmax(bundle["model"](cls_tensor), dim=1)[0]
        top_prob, top_idx = torch.max(cls_probs, dim=0)
    trained_conf = round(float(top_prob.item()), 4)
    trained_class = bundle["index_to_label"].get(int(top_idx.item()), "Mixed Garbage")

    # 2) Pretrained COCO object detection (living people, living animals, indoor/outdoor objects)
    person_area_ratio = 0.0
    person_max_score = 0.0
    animal_area_ratio = 0.0
    animal_max_score = 0.0
    indoor_furniture_detected = False
    outdoor_object_detected = False

    if enable_coco:
        coco_pair = _load_coco_detector()
        if coco_pair is not None:
            detector, det_tf = coco_pair
            img_area = float(rgb_img.width * rgb_img.height) or 1.0
            with torch.no_grad():
                det_out = detector([det_tf(rgb_img)])[0]
            for box, label_t, score_t in zip(
                det_out["boxes"], det_out["labels"], det_out["scores"]
            ):
                score = float(score_t.item())
                label_id = int(label_t.item())
                if score < 0.50:
                    continue
                x1, y1, x2, y2 = box.tolist()
                area_ratio = max(0.0, (x2 - x1) * (y2 - y1)) / img_area
                if label_id == 1:  # person
                    person_area_ratio += area_ratio
                    person_max_score = max(person_max_score, score)
                elif label_id in COCO_ANIMAL_LABELS:
                    animal_area_ratio += area_ratio
                    animal_max_score = max(animal_max_score, score)
                elif label_id in COCO_INDOOR_FURNITURE_LABELS:
                    indoor_furniture_detected = True
                elif label_id in COCO_OUTDOOR_PUBLIC_LABELS:
                    outdoor_object_detected = True

    # 3) Optional CLIP zero-shot semantic screening
    clip_loc = {}
    clip_anim = {}
    clip_haz = {}
    if enable_clip:
        clip_bundle = _load_clip_screener()
        if clip_bundle is not None:
            inputs = clip_bundle["processor"](images=rgb_img, return_tensors="pt")
            with torch.no_grad():
                img_feat = clip_bundle["model"].get_image_features(**inputs)
                if not isinstance(img_feat, torch.Tensor):
                    img_feat = img_feat.pooler_output
                img_feat = img_feat / img_feat.norm(dim=-1, keepdim=True)
            clip_loc = _clip_group_probs(clip_bundle, img_feat, "location_prompts")
            clip_anim = _clip_group_probs(clip_bundle, img_feat, "animal_prompts")
            clip_haz = _clip_group_probs(clip_bundle, img_feat, "hazard_prompts")

    # --- Evaluate Public vs Private Location ---
    location_status = "location_verification_required"
    priv_score = clip_loc.get("private_indoor", 0.0)
    pub_out_score = clip_loc.get("public_outdoor", 0.0)
    pub_in_score = clip_loc.get("public_indoor", 0.0)

    if (indoor_furniture_detected and not outdoor_object_detected and pub_out_score < 0.35) or (
        priv_score >= 0.62 and pub_out_score < 0.25 and not outdoor_object_detected
    ):
        return {
            "ai_status": "completed",
            "ai_is_placeholder": False,
            "model_name": model_name,
            "model_version": model_version,
            "dataset_version": dataset_version,
            "category": "Private Household Waste",
            "fill_level": None,
            "confidence": round(max(priv_score, 0.70 if indoor_furniture_detected else 0.0), 4),
            "hazard_classification": "None",
            "living_being_status": "Clear",
            "location_validation_status": "private_rejected",
            "is_uncertain_hazard": False,
            "is_possible_carcass": False,
            "rejected": True,
            "rejection_reason": (
                "Private indoor household waste detected. Only public environmental waste reports are accepted."
            ),
            "explanation": (
                "Private indoor household waste detected (indoor room/furniture cues). "
                "Reports from private homes or apartments are rejected."
            ),
            "error": None,
        }

    if outdoor_object_detected or pub_out_score >= 0.50:
        location_status = "public_roadside"
    elif pub_in_score >= 0.48:
        location_status = "location_verification_required"

    # --- Evaluate Living Being Exclusion & Possible Animal Carcass ---
    person_thresh = settings.get("person_primary_area_threshold", 0.20)
    living_being_status = "No living person or animal detected as primary subject"

    if person_max_score >= 0.55:
        if person_area_ratio >= person_thresh or trained_conf < 0.55:
            return {
                "ai_status": "completed",
                "ai_is_placeholder": False,
                "model_name": model_name,
                "model_version": model_version,
                "dataset_version": dataset_version,
                "category": "Living Person Detected",
                "fill_level": None,
                "confidence": round(person_max_score, 4),
                "hazard_classification": "None",
                "living_being_status": "Living person detected as primary subject",
                "location_validation_status": location_status,
                "is_uncertain_hazard": False,
                "is_possible_carcass": False,
                "rejected": True,
                "rejection_reason": (
                    "Images primarily showing a living person (or body parts) are not accepted as waste reports."
                ),
                "explanation": (
                    "Living person detected as primary subject. Please take a photo focusing directly on the waste."
                ),
                "error": None,
            }
        living_being_status = (
            "Minor background person detected; environmental waste independently identified as primary subject"
        )

    living_anim_score = clip_anim.get("living_animal", 0.0)
    carcass_score = clip_anim.get("possible_carcass", 0.0)
    is_possible_carcass = False

    if animal_max_score >= 0.52 or living_anim_score >= 0.55 or carcass_score >= 0.55:
        if carcass_score > living_anim_score and carcass_score >= 0.42:
            is_possible_carcass = True
            return {
                "ai_status": "completed",
                "ai_is_placeholder": False,
                "model_name": model_name,
                "model_version": model_version,
                "dataset_version": dataset_version,
                "category": "Possible animal carcass — manual verification required",
                "fill_level": "Biological Hazard Assessment",
                "confidence": round(max(carcass_score, animal_max_score), 4),
                "hazard_classification": "Possible biological hazard — manual verification required",
                "living_being_status": "Possible animal carcass — manual verification required",
                "location_validation_status": location_status,
                "is_uncertain_hazard": True,
                "is_possible_carcass": True,
                "rejected": False,
                "rejection_reason": None,
                "explanation": (
                    "Animal detected with possible carcass cues; cannot confirm solely from posture. "
                    "Escalated for manual verification (Priority 2 — High)."
                ),
                "error": None,
            }

        # Living animal detected
        if animal_area_ratio >= 0.15 or living_anim_score >= 0.55 or trained_conf < 0.60:
            return {
                "ai_status": "completed",
                "ai_is_placeholder": False,
                "model_name": model_name,
                "model_version": model_version,
                "dataset_version": dataset_version,
                "category": "Living Animal Detected",
                "fill_level": None,
                "confidence": round(max(animal_max_score, living_anim_score), 4),
                "hazard_classification": "None",
                "living_being_status": "Living animal detected",
                "location_validation_status": location_status,
                "is_uncertain_hazard": False,
                "is_possible_carcass": False,
                "rejected": True,
                "rejection_reason": (
                    "Images primarily showing living animals are not accepted as environmental waste reports."
                ),
                "explanation": "Living animal detected as primary subject.",
                "error": None,
            }
        living_being_status = "Living animal near independently identifiable waste"

    # --- Evaluate Hazardous Materials, Smoke/Vapor & Waste Categories ---
    fume_score = clip_haz.get("chemical_spill_fumes", 0.0)
    chem_oil_score = clip_haz.get("chemical_container_or_oil", 0.0)
    biomed_score = clip_haz.get("biomedical_waste", 0.0)
    ewaste_score = clip_haz.get("ewaste_batteries", 0.0)
    const_score = clip_haz.get("construction_debris", 0.0)
    clean_score = clip_haz.get("clean_no_waste", 0.0)

    final_category = trained_class
    final_conf = trained_conf
    hazard_classification = "No acute hazard detected"
    is_uncertain_hazard = False

    if fume_score >= 0.36:
        final_category = "Potential hazardous material — verification required (visible smoke/vapor/spill)"
        final_conf = round(fume_score, 4)
        hazard_classification = "Potential hazardous material — verification required (cannot confirm toxic gas by camera alone)"
        is_uncertain_hazard = True
    elif chem_oil_score >= 0.38:
        final_category = "Potential hazardous material — chemical container or oil spill"
        final_conf = round(chem_oil_score, 4)
        hazard_classification = "Potential hazardous material — verification required"
        is_uncertain_hazard = chem_oil_score < settings.get("critical_confidence_threshold", 0.72)
    elif biomed_score >= 0.40:
        final_category = "Medical / biomedical waste"
        final_conf = round(biomed_score, 4)
        hazard_classification = "Potential biological/biomedical hazard — verification required"
        is_uncertain_hazard = biomed_score < settings.get("high_confidence_threshold", 0.55)
    elif ewaste_score >= 0.45:
        final_category = "Batteries and electronic waste"
        final_conf = round(ewaste_score, 4)
        hazard_classification = "Potential e-waste / battery hazard"
    elif const_score >= 0.48 and trained_class == "Mixed Garbage":
        final_category = "Construction debris"
        final_conf = round(const_score, 4)
    elif clean_score >= 0.62 and trained_conf < 0.65:
        return {
            "ai_status": "completed",
            "ai_is_placeholder": False,
            "model_name": model_name,
            "model_version": model_version,
            "dataset_version": dataset_version,
            "category": "No detectable environmental problem",
            "fill_level": "Not Full / Clean",
            "confidence": round(clean_score, 4),
            "hazard_classification": "None",
            "living_being_status": living_being_status,
            "location_validation_status": location_status,
            "is_uncertain_hazard": False,
            "is_possible_carcass": False,
            "rejected": True,
            "rejection_reason": "No clear environmental waste or hazard detected in the photograph.",
            "explanation": "No detectable environmental problem identified.",
            "error": None,
        }

    min_conf = settings.get("min_confidence_threshold", 0.45)
    if final_conf < min_conf and not is_uncertain_hazard:
        return {
            "ai_status": "completed",
            "ai_is_placeholder": False,
            "model_name": model_name,
            "model_version": model_version,
            "dataset_version": dataset_version,
            "category": f"Uncertain ({final_category}) — manual verification required",
            "fill_level": "Unable to Assess",
            "confidence": final_conf,
            "hazard_classification": hazard_classification,
            "living_being_status": living_being_status,
            "location_validation_status": location_status,
            "is_uncertain_hazard": True,
            "is_possible_carcass": False,
            "rejected": False,
            "rejection_reason": None,
            "explanation": (
                f"Low AI prediction confidence ({final_conf:.0%} < {min_conf:.0%}). "
                "Flagged for human verification rather than guessing."
            ),
            "error": None,
        }

    fill_level = (
        "Full/Overflowing"
        if final_category == "Overflowing Public Dustbin"
        else "Environmental Waste Detected"
    )
    loc_note = (
        "Location verification required."
        if location_status == "location_verification_required"
        else f"Location screened as {location_status.replace('_', ' ')}."
    )
    return {
        "ai_status": "completed",
        "ai_is_placeholder": False,
        "model_name": model_name,
        "model_version": model_version,
        "dataset_version": dataset_version,
        "category": final_category,
        "fill_level": fill_level,
        "confidence": final_conf,
        "hazard_classification": hazard_classification,
        "living_being_status": living_being_status,
        "location_validation_status": location_status,
        "is_uncertain_hazard": is_uncertain_hazard,
        "is_possible_carcass": False,
        "rejected": False,
        "rejection_reason": None,
        "explanation": (
            f"Classified as {final_category} (confidence {final_conf:.0%}). "
            f"{hazard_classification}. {loc_note}"
        ),
        "error": None,
    }
