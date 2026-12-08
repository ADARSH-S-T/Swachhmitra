"""Configurable priority & severity assignment rules for environmental reports."""

import json
from flask import current_app
from ..extensions import db
from ..models import SystemSetting

DEFAULT_PRIORITY_SETTINGS = {
    "critical_confidence_threshold": 0.72,
    "high_confidence_threshold": 0.55,
    "min_confidence_threshold": 0.45,
    "person_primary_area_threshold": 0.20,
    "clean_bin_confidence_threshold": 0.70,
}


def get_priority_settings() -> dict:
    """Return active priority & threshold configuration (DB overrides Config defaults)."""
    settings = {
        "critical_confidence_threshold": float(
            current_app.config.get("CRITICAL_CONFIDENCE_THRESHOLD", 0.72)
        ),
        "high_confidence_threshold": float(
            current_app.config.get("HIGH_CONFIDENCE_THRESHOLD", 0.55)
        ),
        "min_confidence_threshold": float(
            current_app.config.get("AI_MIN_CONFIDENCE_THRESHOLD", 0.45)
        ),
        "person_primary_area_threshold": float(
            current_app.config.get("PERSON_PRIMARY_AREA_THRESHOLD", 0.20)
        ),
        "clean_bin_confidence_threshold": float(
            current_app.config.get("CLEAN_BIN_CONFIDENCE_THRESHOLD", 0.70)
        ),
    }
    try:
        row = SystemSetting.query.filter_by(key="priority_thresholds").first()
        if row and row.value:
            parsed = json.loads(row.value)
            for k in settings:
                if k in parsed and parsed[k] is not None:
                    settings[k] = float(parsed[k])
    except Exception:  # noqa: BLE001
        pass
    return settings


def save_priority_settings(updates: dict) -> dict:
    """Validate and persist admin-configured priority thresholds."""
    current = get_priority_settings()
    for key in DEFAULT_PRIORITY_SETTINGS:
        if key in updates and updates[key] is not None:
            val = float(updates[key])
            if not (0.05 <= val <= 0.99):
                raise ValueError(f"Threshold '{key}' must be between 0.05 and 0.99.")
            current[key] = round(val, 4)

    row = SystemSetting.query.filter_by(key="priority_thresholds").first()
    if not row:
        row = SystemSetting(key="priority_thresholds", value=json.dumps(current))
        db.session.add(row)
    else:
        row.value = json.dumps(current)
    return current


def determine_priority_and_verification(
    category: str,
    hazard_classification: str,
    confidence: float | None,
    settings: dict,
    is_uncertain_hazard: bool = False,
    is_possible_carcass: bool = False,
) -> tuple[str, str, str, str]:
    """Compute (priority, severity, eligibility_status, verification_status) from evidence.

    Rules:
    - Priority 1 (CRITICAL): Confirmed/high-confidence chemical spill or credible visible
      chemical + smoke/fume hazard. Uncertain critical hazards get 'Urgent verification required'.
    - Priority 2 (HIGH): Suspected dead animal / biological / biomedical waste.
    - Priority 3 (MEDIUM): Overflowing dustbins, large illegal dumping, construction debris, mixed garbage.
    - Priority 4 (NORMAL): Ordinary small litter / non-overflowing bin / minor recyclables.
    """
    crit_thresh = settings["critical_confidence_threshold"]
    high_thresh = settings["high_confidence_threshold"]
    conf = confidence if confidence is not None else 0.0
    cat_lower = (category or "").lower()
    haz_lower = (hazard_classification or "").lower()

    # Priority 1 — CRITICAL (chemical spills / possible toxic fumes)
    if "chemical spill" in cat_lower or "gas" in haz_lower or "fume" in haz_lower or "smoke" in cat_lower or "vapor" in cat_lower:
        if conf >= crit_thresh and not is_uncertain_hazard and "chemical spill" in cat_lower:
            return "CRITICAL", "Critical", "eligible", "verified"
        return "CRITICAL", "Critical", "pending_verification", "urgent_verification_required"

    if "chemical container" in cat_lower or "oil spill" in cat_lower or "industrial waste" in cat_lower:
        if conf >= crit_thresh and not is_uncertain_hazard:
            return "HIGH", "High", "eligible", "verified"
        return "HIGH", "High", "pending_verification", "urgent_verification_required"

    # Priority 2 — HIGH (biological / medical / carcass)
    if is_possible_carcass or "animal carcass" in cat_lower or "dead animal" in cat_lower:
        return "HIGH", "High", "pending_verification", "pending_human_verification"

    if "biomedical" in cat_lower or "medical" in cat_lower or "biological" in cat_lower:
        if conf >= high_thresh and not is_uncertain_hazard:
            return "HIGH", "High", "eligible", "verified"
        return "HIGH", "High", "pending_verification", "urgent_verification_required"

    # Priority 3 — MEDIUM (overflowing bins, illegal dumping, construction debris, e-waste, mixed garbage)
    if any(
        kw in cat_lower
        for kw in (
            "overflowing",
            "illegal dumping",
            "mixed garbage",
            "construction debris",
            "e-waste",
            "batteries",
        )
    ):
        if is_uncertain_hazard or "uncertain" in cat_lower or "unable to assess" in cat_lower:
            return "MEDIUM", "Medium", "pending_verification", "pending_human_verification"
        return "MEDIUM", "Medium", "eligible", "verified"

    # Priority 4 — NORMAL (ordinary litter / recyclables / empty bin / uncertain)
    if is_uncertain_hazard or "uncertain" in cat_lower or "unable to assess" in cat_lower:
        return "NORMAL", "Normal", "pending_verification", "pending_human_verification"
    return "NORMAL", "Normal", "eligible", "verified"
