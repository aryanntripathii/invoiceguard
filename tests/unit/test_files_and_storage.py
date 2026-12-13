"""Unit: file sniffing and local storage path safety."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.errors import PayloadTooLargeError, UnsupportedMediaTypeError, ValidationAppError
from app.core.files import is_encrypted_pdf, prepare_upload, safe_display_filename, sniff_mime
from app.core.storage import LocalStorage

pytestmark = pytest.mark.unit


def test_sniff_supported_types():
    assert sniff_mime(b"%PDF-1.7\n")[0] == "application/pdf"
    assert sniff_mime(b"\x89PNG\r\n\x1a\nxxxx")[0] == "image/png"
    assert sniff_mime(b"\xff\xd8\xff\xe0rest")[0] == "image/jpeg"
    assert sniff_mime(b"RIFF....WEBP....")[0] == "image/webp"


def test_sniff_rejects_unknown_and_empty():
    with pytest.raises(UnsupportedMediaTypeError):
        sniff_mime(b"MZ\x90\x00")  # EXE
    with pytest.raises(UnsupportedMediaTypeError):
        sniff_mime(b"")


def test_encrypted_pdf_heuristic():
    plain = b"%PDF-1.4\n1 0 obj<<>>endobj"
    encrypted = b"%PDF-1.4\ntrailer<< /Encrypt 2 0 R >>"
    assert not is_encrypted_pdf(plain)
    assert is_encrypted_pdf(encrypted)
    with pytest.raises(ValidationAppError):
        prepare_upload(encrypted + b"xxxx", max_bytes=1024)


def test_size_limit_and_sha():
    with pytest.raises(PayloadTooLargeError):
        prepare_upload(b"%PDF-1.4\n" + b"x" * 100, max_bytes=10)
    sniffed = prepare_upload(b"%PDF-1.4\nhello", max_bytes=1024)
    assert len(sniffed.sha256) == 64
    assert sniffed.size_bytes > 0


def test_safe_display_filename_strips_paths():
    assert ".." not in safe_display_filename("../../etc/passwd.pdf")
    assert safe_display_filename("C:\\\\Windows\\\\invoice.pdf").endswith("invoice.pdf")


def test_local_storage_blocks_traversal(tmp_path):
    store = LocalStorage(tmp_path)
    store.put("tenant/a.pdf", b"%PDF")
    assert store.exists("tenant/a.pdf")
    assert store.get("tenant/a.pdf") == b"%PDF"
    # ".." is stripped — object must remain under the storage root
    store.put("../escape.pdf", b"x")
    store.put("ok/../still.pdf", b"y")
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert tmp_path.resolve() in path.resolve().parents or path.resolve().parent == tmp_path.resolve()
    assert not (tmp_path.parent / "escape.pdf").exists()
