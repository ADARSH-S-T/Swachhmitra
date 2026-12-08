import re

CANONICAL_CLASSES = [
    "Not Full",
    "Almost Full",
    "Full/Overflowing",
    "Unable to Assess",
]

# Explicit mapping for folder names and minor punctuation/spacing variants ONLY.
# Unrelated material labels (e.g., plastic, paper, metal) are intentionally NOT mapped.
LABEL_ALIASES = {
    "not full": "Not Full",
    "not_full": "Not Full",
    "not-full": "Not Full",
    "almost full": "Almost Full",
    "almost_full": "Almost Full",
    "almost-full": "Almost Full",
    "full/overflowing": "Full/Overflowing",
    "full_overflowing": "Full/Overflowing",
    "full-overflowing": "Full/Overflowing",
    "full overflowing": "Full/Overflowing",
    "overflowing": "Full/Overflowing",
    "unable to assess": "Unable to Assess",
    "unable_to_assess": "Unable to Assess",
    "unable-to-assess": "Unable to Assess",
}

SUPPORTED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def normalize_label(raw_label: str) -> str | None:
    """Normalize a folder or CSV label to a canonical bin-fill class, or return None if invalid."""
    cleaned = re.sub(r"\s+", " ", (raw_label or "").strip().lower())
    return LABEL_ALIASES.get(cleaned)
