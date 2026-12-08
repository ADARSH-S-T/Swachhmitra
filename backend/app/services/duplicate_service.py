import json
import math
from flask import current_app
from ..extensions import db
from ..models import DuplicateCandidate, WasteReport, utc_now
from .audit_service import record_audit_log
from .geo_service import haversine_distance_meters

RESOLVED_STATUSES = ("collected", "completed", "closed", "rejected")


def compute_phash_similarity(hash_a: str | None, hash_b: str | None) -> float | None:
    """Compute normalized similarity (0.0 to 1.0) between two 64-bit hex dHash strings."""
    if not hash_a or not hash_b or len(hash_a) != len(hash_b):
        return None
    try:
        int_a = int(hash_a, 16)
        int_b = int(hash_b, 16)
    except ValueError:
        return None

    bit_length = len(hash_a) * 4
    hamming_distance = (int_a ^ int_b).bit_count()
    return max(0.0, 1.0 - (hamming_distance / bit_length))


def compute_embedding_similarity(emb_a: list[float] | None, emb_b_raw: str | list[float] | None) -> float | None:
    """Compute cosine similarity between two L2-normalized visual embeddings."""
    if not emb_a or not emb_b_raw:
        return None
    if isinstance(emb_b_raw, str):
        try:
            emb_b = json.loads(emb_b_raw)
        except json.JSONDecodeError:
            return None
    else:
        emb_b = emb_b_raw

    if not isinstance(emb_b, list) or len(emb_a) != len(emb_b):
        return None

    dot = sum(a * b for a, b in zip(emb_a, emb_b))
    norm_a = math.sqrt(sum(a * a for a in emb_a))
    norm_b = math.sqrt(sum(b * b for b in emb_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return None
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def evaluate_duplicate_status(
    image_sha256: str,
    image_phash: str | None,
    image_embedding: list[float] | None,
    latitude: float,
    longitude: float,
    exclude_report_id: int | None = None,
) -> dict:
    """Evaluate exact SHA-256, perceptual similarity, and 20m geographic duplicates.

    - Exact SHA-256 match against an unresolved report -> exact_duplicate (even >20m).
    - Visually similar image within 20m against an unresolved report -> nearby_duplicate.
    - Visually distinct image within 20m -> allowed (not merged as duplicate).
    - Match against a resolved ('collected'/'closed') report -> allowed as recurring incident.
    """
    max_distance_m = float(current_app.config.get("DUPLICATE_DISTANCE_METERS", 20.0))
    min_phash_sim = float(current_app.config.get("DUPLICATE_MIN_IMAGE_SIMILARITY", 0.72))
    min_emb_sim = float(current_app.config.get("DUPLICATE_EMBEDDING_SIMILARITY", 0.84))

    query = WasteReport.query.filter(WasteReport.status != "duplicate_confirmed")
    if exclude_report_id is not None:
        query = query.filter(WasteReport.id != exclude_report_id)
    existing_reports = query.order_by(WasteReport.created_at.desc()).all()

    exact_match = None
    nearby_match = None
    nearby_distinct_count = 0
    resolved_nearby_match = None
    flagged_candidates = []

    for existing in existing_reports:
        distance = haversine_distance_meters(
            latitude, longitude, existing.latitude, existing.longitude
        )
        phash_sim = compute_phash_similarity(image_phash, existing.image_phash)
        emb_sim = compute_embedding_similarity(image_embedding, existing.image_embedding)
        combined_sim = max(
            s for s in (phash_sim, emb_sim) if s is not None
        ) if (phash_sim is not None or emb_sim is not None) else None

        is_exact_hash = bool(image_sha256 and existing.image_sha256 == image_sha256)
        is_visually_similar = (
            (phash_sim is not None and phash_sim >= min_phash_sim)
            or (emb_sim is not None and emb_sim >= min_emb_sim)
        )

        if existing.status in RESOLVED_STATUSES:
            if (is_exact_hash or (distance <= max_distance_m and is_visually_similar)) and resolved_nearby_match is None:
                resolved_nearby_match = {
                    "report": existing,
                    "distance_meters": round(distance, 2),
                    "similarity": round(combined_sim, 4) if combined_sim is not None else None,
                }
            continue

        # Unresolved active reports
        if is_exact_hash:
            match_info = {
                "report": existing,
                "distance_meters": round(distance, 2),
                "similarity": 1.0,
                "match_type": "exact_image_hash",
            }
            if exact_match is None:
                exact_match = match_info
            flagged_candidates.append(match_info)
        elif distance <= max_distance_m:
            if is_visually_similar:
                match_info = {
                    "report": existing,
                    "distance_meters": round(distance, 2),
                    "similarity": round(combined_sim, 4) if combined_sim is not None else None,
                    "match_type": "nearby_perceptual_match",
                }
                if nearby_match is None:
                    nearby_match = match_info
                flagged_candidates.append(match_info)
            else:
                nearby_distinct_count += 1

    if exact_match:
        rep = exact_match["report"]
        return {
            "is_duplicate": True,
            "duplicate_status": "exact_duplicate",
            "allow_override": False,
            "message": (
                f"Exact duplicate image detected. Matches unresolved report {rep.public_id} "
                f"({exact_match['distance_meters']} m away, status: {rep.status})."
            ),
            "existing_report": rep.to_public_dict(),
            "distance_meters": exact_match["distance_meters"],
            "image_similarity": 1.0,
            "nearby_distinct_count": nearby_distinct_count,
            "candidates": flagged_candidates,
        }

    if nearby_match:
        rep = nearby_match["report"]
        sim_pct = (
            f"{round(nearby_match['similarity'] * 100)}%"
            if nearby_match["similarity"] is not None
            else "N/A"
        )
        return {
            "is_duplicate": True,
            "duplicate_status": "nearby_duplicate",
            "allow_override": True,
            "message": (
                f"Potential duplicate detected within {max_distance_m:.0f} m: matches unresolved "
                f"report {rep.public_id} ({nearby_match['distance_meters']} m away, visual similarity: {sim_pct}). "
                "View the existing report or confirm if this is a different environmental issue."
            ),
            "existing_report": rep.to_public_dict(),
            "distance_meters": nearby_match["distance_meters"],
            "image_similarity": nearby_match["similarity"],
            "nearby_distinct_count": nearby_distinct_count,
            "candidates": flagged_candidates,
        }

    if resolved_nearby_match:
        rep = resolved_nearby_match["report"]
        return {
            "is_duplicate": False,
            "duplicate_status": "resolved_nearby_new_incident",
            "allow_override": True,
            "message": (
                f"A previous report at this location ({rep.public_id}) is already {rep.status}. "
                "New submission is allowed as a separate or recurring incident."
            ),
            "existing_report": rep.to_public_dict(),
            "distance_meters": resolved_nearby_match["distance_meters"],
            "image_similarity": resolved_nearby_match["similarity"],
            "nearby_distinct_count": nearby_distinct_count,
            "candidates": [],
        }

    if nearby_distinct_count > 0:
        return {
            "is_duplicate": False,
            "duplicate_status": "nearby_distinct_allowed",
            "allow_override": True,
            "message": (
                f"Found {nearby_distinct_count} unresolved report(s) within {max_distance_m:.0f} m, "
                "but the waste image appears visually distinct. Allowed as a separate report."
            ),
            "existing_report": None,
            "distance_meters": None,
            "image_similarity": None,
            "nearby_distinct_count": nearby_distinct_count,
            "candidates": [],
        }

    return {
        "is_duplicate": False,
        "duplicate_status": "none",
        "allow_override": True,
        "message": "No matching unresolved duplicate report detected.",
        "existing_report": None,
        "distance_meters": None,
        "image_similarity": None,
        "nearby_distinct_count": 0,
        "candidates": [],
    }


def detect_duplicate_candidates(new_report: WasteReport, duplicate_eval: dict | None = None) -> list[DuplicateCandidate]:
    """Persist DuplicateCandidate review records for flagged nearby/similar matches."""
    if duplicate_eval is None:
        emb = json.loads(new_report.image_embedding) if new_report.image_embedding else None
        duplicate_eval = evaluate_duplicate_status(
            image_sha256=new_report.image_sha256 or "",
            image_phash=new_report.image_phash,
            image_embedding=emb,
            latitude=new_report.latitude,
            longitude=new_report.longitude,
            exclude_report_id=new_report.id,
        )

    candidates = duplicate_eval.get("candidates") or []
    created_candidates = []
    for item in candidates:
        existing = item["report"]
        dc = DuplicateCandidate(
            report_id=new_report.id,
            candidate_report_id=existing.id,
            distance_meters=item["distance_meters"],
            image_similarity=item["similarity"],
            review_status="pending",
        )
        db.session.add(dc)
        created_candidates.append(dc)

    if created_candidates:
        new_report.review_state = "duplicate_flagged"
        record_audit_log(
            action="DUPLICATE_CANDIDATES_FLAGGED",
            entity_type="WasteReport",
            entity_id=new_report.public_id,
            user_id=None,
            details={
                "candidate_count": len(created_candidates),
                "duplicate_status": duplicate_eval.get("duplicate_status"),
            },
        )
    else:
        new_report.review_state = "clear"

    return created_candidates


def apply_duplicate_review(
    candidate: DuplicateCandidate,
    decision: str,
    reviewer_id: int,
    note: str | None = None,
) -> DuplicateCandidate:
    """Apply an admin review decision ('confirmed_duplicate' or 'dismissed') safely."""
    if decision not in ("confirmed_duplicate", "dismissed"):
        raise ValueError("Review decision must be 'confirmed_duplicate' or 'dismissed'.")

    candidate.review_status = decision
    candidate.reviewed_by_id = reviewer_id
    candidate.review_note = (note or "").strip() or None
    candidate.reviewed_at = utc_now()

    report = candidate.report
    if report:
        if decision == "confirmed_duplicate":
            report.review_state = "duplicate_confirmed"
            report.status = "duplicate_confirmed"
        else:
            other_pending = DuplicateCandidate.query.filter(
                DuplicateCandidate.report_id == report.id,
                DuplicateCandidate.id != candidate.id,
                DuplicateCandidate.review_status == "pending",
            ).count()
            if other_pending == 0 and report.review_state == "duplicate_flagged":
                report.review_state = "dismissed"

    record_audit_log(
        action="REVIEW_DUPLICATE_CANDIDATE",
        entity_type="DuplicateCandidate",
        entity_id=candidate.id,
        user_id=reviewer_id,
        details={
            "decision": decision,
            "report_id": candidate.report_id,
            "candidate_report_id": candidate.candidate_report_id,
            "note": candidate.review_note,
        },
    )
    return candidate
