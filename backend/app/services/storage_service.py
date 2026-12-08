import hashlib
import io
import math
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image, ImageOps, UnidentifiedImageError
from flask import current_app
from werkzeug.datastructures import FileStorage


class FileValidationError(ValueError):
    """Raised when an uploaded file fails security, type, or size checks."""


def _get_extension(filename: str) -> str:
    if "." not in filename:
        return ""
    return filename.rsplit(".", 1)[1].strip().lower()


def validate_image_upload(file_storage: FileStorage) -> dict:
    """Validate an uploaded image without saving it to permanent storage yet.

    Returns normalized bytes, extension, normalized RGB SHA-256, perceptual dHash,
    and compact visual embedding vector.
    """
    if file_storage is None or not file_storage.filename:
        raise FileValidationError("An image file is required.")

    filename = file_storage.filename
    ext = _get_extension(filename)
    allowed_exts = current_app.config["ALLOWED_IMAGE_EXTENSIONS"]
    allowed_mimes = current_app.config["ALLOWED_IMAGE_MIME_TYPES"]

    if ext not in allowed_exts:
        raise FileValidationError(
            f"Unsupported file type '.{ext or 'unknown'}'. Allowed types: {', '.join(sorted(allowed_exts))}."
        )

    mimetype = (file_storage.mimetype or "").lower()
    if mimetype and mimetype not in allowed_mimes:
        raise FileValidationError(
            f"Unsupported MIME type '{mimetype}'. Only JPG, PNG, and WEBP images are allowed."
        )

    raw_bytes = file_storage.read()
    # Reset stream so callers can inspect if needed
    if hasattr(file_storage, "stream") and hasattr(file_storage.stream, "seek"):
        file_storage.stream.seek(0)

    max_bytes = current_app.config["MAX_CONTENT_LENGTH"]
    if not raw_bytes:
        raise FileValidationError("Uploaded image file is empty.")
    if len(raw_bytes) > max_bytes:
        max_mb = current_app.config["MAX_UPLOAD_SIZE_MB"]
        raise FileValidationError(f"Image exceeds maximum allowed size of {max_mb} MB.")

    # Verify full image decoding to block spoofed/corrupted files
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            img_format = (img.format or "").upper()
            if img_format not in {"JPEG", "PNG", "WEBP"}:
                raise FileValidationError("File content is not a valid JPG, PNG, or WEBP image.")
            rgb_img = ImageOps.exif_transpose(img).convert("RGB")
            width, height = rgb_img.size
            image_sha256 = compute_normalized_sha256(rgb_img)
            phash = compute_dhash(rgb_img)
            embedding = compute_visual_embedding(rgb_img)
    except FileValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError):
        raise FileValidationError("Uploaded file is corrupted or could not be decoded as an image.")

    return {
        "raw_bytes": raw_bytes,
        "ext": ext,
        "width": width,
        "height": height,
        "image_sha256": image_sha256,
        "image_phash": phash,
        "image_embedding": embedding,
    }


def save_validated_image_bytes(raw_bytes: bytes, ext: str, subfolder: str = "reports") -> str:
    """Persist already-validated image bytes safely with a UUID filename."""
    safe_subfolder = subfolder.strip("/\\")
    if not safe_subfolder or ".." in safe_subfolder or "/" in safe_subfolder or "\\" in safe_subfolder:
        raise FileValidationError("Invalid storage folder.")

    month_bucket = datetime.now(timezone.utc).strftime("%Y%m")
    safe_filename = f"{uuid.uuid4().hex}.{ext}"
    relative_path = Path(safe_subfolder) / month_bucket / safe_filename

    upload_root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    target_path = (upload_root / relative_path).resolve()

    if not _is_within_directory(target_path, upload_root):
        raise FileValidationError("Invalid file destination path.")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    with open(target_path, "wb") as out_file:
        out_file.write(raw_bytes)

    return relative_path.as_posix()


def validate_and_save_image(file_storage: FileStorage, subfolder: str = "reports") -> tuple[str, str | None]:
    """Validate and immediately save an uploaded image (backward-compatible helper)."""
    validated = validate_image_upload(file_storage)
    rel_path = save_validated_image_bytes(validated["raw_bytes"], validated["ext"], subfolder=subfolder)
    return rel_path, validated["image_phash"]


def compute_normalized_sha256(rgb_image: Image.Image) -> str:
    """Hash normalized RGB pixel data + dimensions so identical images match across filenames/EXIF."""
    h = hashlib.sha256()
    h.update(f"{rgb_image.width}x{rgb_image.height}:".encode("ascii"))
    h.update(rgb_image.tobytes())
    return h.hexdigest()


def compute_dhash(image: Image.Image, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (dHash) hex string for image similarity."""
    grayscale = image.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    if hasattr(grayscale, "get_flattened_data"):
        pixels = list(grayscale.get_flattened_data())
    else:
        pixels = list(grayscale.getdata())
    bits = []
    for row in range(hash_size):
        row_offset = row * (hash_size + 1)
        for col in range(hash_size):
            left = pixels[row_offset + col]
            right = pixels[row_offset + col + 1]
            bits.append("1" if left > right else "0")
    bit_string = "".join(bits)
    return f"{int(bit_string, 2):016x}"


def compute_visual_embedding(image: Image.Image) -> list[float]:
    """Compute a mean-centered, L2-normalized spatial RGB descriptor for cross-angle similarity."""
    thumb = image.convert("RGB").resize((8, 8), Image.Resampling.BILINEAR)
    raw = list(thumb.get_flattened_data()) if hasattr(thumb, "get_flattened_data") else list(thumb.getdata())
    vec = []
    for r, g, b in raw:
        vec.extend([r / 255.0, g / 255.0, b / 255.0])
    mean_val = sum(vec) / len(vec)
    centered = [v - mean_val for v in vec]
    norm = math.sqrt(sum(v * v for v in centered)) or 1.0
    return [round(v / norm, 5) for v in centered]


def resolve_safe_upload_path(relative_path: str) -> Path | None:
    """Resolve a relative upload path safely, preventing path traversal."""
    if not relative_path:
        return None
    normalized = relative_path.replace("\\", "/").lstrip("/")
    if ".." in Path(normalized).parts:
        return None

    upload_root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    candidate = (upload_root / normalized).resolve()
    if not _is_within_directory(candidate, upload_root):
        return None
    if not candidate.is_file():
        return None
    return candidate


def _is_within_directory(target: Path, root: Path) -> bool:
    try:
        target.relative_to(root)
        return True
    except ValueError:
        return os.path.commonpath([str(target), str(root)]) == str(root)
