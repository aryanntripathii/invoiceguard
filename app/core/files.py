from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.core.errors import PayloadTooLargeError, UnsupportedMediaTypeError, ValidationAppError

# Magic-byte signatures
SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"RIFF", "image/webp", "webp"),  # WEBP also has WEBP at offset 8
]


@dataclass(frozen=True)
class SniffedFile:
    content: bytes
    mime_type: str
    extension: str
    sha256: str
    size_bytes: int


def _is_webp(data: bytes) -> bool:
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def sniff_mime(data: bytes) -> tuple[str, str]:
    if not data:
        raise UnsupportedMediaTypeError("Empty file")
    if data.startswith(b"%PDF-"):
        return "application/pdf", "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if _is_webp(data):
        return "image/webp", "webp"
    raise UnsupportedMediaTypeError("Unsupported file type (allowed: PDF, PNG, JPEG, WEBP)")


def is_encrypted_pdf(data: bytes) -> bool:
    """Heuristic: /Encrypt dictionary in PDF trailer/body."""
    if not data.startswith(b"%PDF-"):
        return False
    # Search a bounded window to avoid scanning huge files
    window = data[: min(len(data), 2_000_000)]
    return bool(re.search(br"/Encrypt[\s/<]", window))


def prepare_upload(content: bytes, *, max_bytes: int, filename: str | None = None) -> SniffedFile:
    if len(content) > max_bytes:
        raise PayloadTooLargeError(f"File exceeds {max_bytes} bytes")
    mime, ext = sniff_mime(content)
    if mime == "application/pdf" and is_encrypted_pdf(content):
        raise ValidationAppError("Encrypted PDFs are not supported", code="ENCRYPTED_PDF")
    digest = hashlib.sha256(content).hexdigest()
    return SniffedFile(
        content=content,
        mime_type=mime,
        extension=ext,
        sha256=digest,
        size_bytes=len(content),
    )


def safe_display_filename(name: str | None) -> str:
    raw = (name or "upload").strip() or "upload"
    # Strip path components — never use as a filesystem path
    raw = raw.replace("\\", "/").split("/")[-1]
    return raw[:200]
