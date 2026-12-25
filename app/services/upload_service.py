"""Strict server-side image upload validation and safe storage."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

from app.config import settings

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}

ALLOWED_MIME_TYPES: set[str] = {
    "image/jpeg",
    "image/png",
    "image/webp",
}

ALLOWED_PIL_FORMATS: set[str] = {"JPEG", "PNG", "WEBP"}


class UploadValidationError(Exception):
    """Raised when an uploaded image fails security or format validation."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def ensure_upload_dir() -> Path:
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    return settings.upload_dir.resolve()


async def validate_and_save_image(upload: UploadFile | None) -> str | None:
    """Validate file extension, MIME type, size, and binary image integrity.

    Returns the safe generated filename (stored inside UPLOAD_DIR) or None if no file uploaded.
    """
    if upload is None or not upload.filename or not upload.filename.strip():
        return None

    original_name = Path(upload.filename).name
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadValidationError(
            "Invalid image format. Please upload a JPG, PNG, or WebP image."
        )

    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_MIME_TYPES:
        raise UploadValidationError(
            "Invalid image MIME type. Only image/jpeg, image/png, and image/webp are allowed."
        )

    max_bytes = settings.max_upload_size_bytes
    raw_bytes = await upload.read(max_bytes + 1)
    if not raw_bytes:
        raise UploadValidationError("The uploaded image file is empty.")
    if len(raw_bytes) > max_bytes:
        raise UploadValidationError(
            f"Image file is too large. Maximum allowed size is {settings.max_upload_size_mb} MB."
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img_format = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise UploadValidationError(
            "The uploaded file is not a valid or readable image."
        ) from exc

    if img_format not in ALLOWED_PIL_FORMATS:
        raise UploadValidationError(
            "Image content does not match a permitted format (JPG, PNG, or WebP)."
        )

    expected_format = ALLOWED_EXTENSIONS[ext]
    if img_format != expected_format:
        raise UploadValidationError(
            "Image file extension does not match its actual content."
        )

    safe_ext = ".jpg" if expected_format == "JPEG" else f".{expected_format.lower()}"
    safe_filename = f"{uuid.uuid4().hex}{safe_ext}"

    upload_dir = ensure_upload_dir()
    destination = (upload_dir / safe_filename).resolve()

    if destination.parent != upload_dir:
        raise UploadValidationError("Invalid upload path detected.")

    destination.write_bytes(raw_bytes)
    return safe_filename


def remove_uploaded_image(image_path: str | None) -> None:
    """Safely delete a previously uploaded file inside UPLOAD_DIR (never touches static assets)."""
    if not image_path or image_path.startswith("/static/"):
        return

    upload_dir = ensure_upload_dir()
    filename = Path(image_path.replace("/uploads/", "")).name
    target = (upload_dir / filename).resolve()
    if target.parent == upload_dir and target.is_file():
        target.unlink(missing_ok=True)
