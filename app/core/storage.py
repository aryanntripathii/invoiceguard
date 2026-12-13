from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import AppError


class StorageBackend(ABC):
    @abstractmethod
    def put(self, key: str, data: bytes) -> None: ...

    @abstractmethod
    def get(self, key: str) -> bytes: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    @abstractmethod
    def exists(self, key: str) -> bool: ...


class LocalStorage(StorageBackend):
    def __init__(self, root: Path | None = None):
        self.root = root or get_settings().storage_path()

    def _path(self, key: str) -> Path:
        safe = key.replace("..", "").lstrip("/")
        path = (self.root / safe).resolve()
        if not str(path).startswith(str(self.root.resolve())):
            raise ValueError("Invalid storage key")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            path.unlink()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


class SupabaseStorage(StorageBackend):
    """Private bucket via Supabase Storage REST API (service role only)."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.base = self.settings.supabase_url.rstrip("/")
        self.bucket = self.settings.supabase_storage_bucket
        self.headers = {
            "Authorization": f"Bearer {self.settings.supabase_service_role_key}",
            "apikey": self.settings.supabase_service_role_key,
        }

    def _object_url(self, key: str) -> str:
        safe = key.replace("..", "").lstrip("/")
        return f"{self.base}/storage/v1/object/{self.bucket}/{safe}"

    def put(self, key: str, data: bytes) -> None:
        url = self._object_url(key)
        headers = {
            **self.headers,
            "Content-Type": "application/octet-stream",
            "x-upsert": "true",
        }
        with httpx.Client(timeout=60.0) as client:
            res = client.post(url, content=data, headers=headers)
            if res.status_code >= 400:
                raise AppError(
                    f"Supabase storage upload failed: {res.status_code} {res.text[:200]}",
                    code="STORAGE_ERROR",
                    status_code=502,
                )

    def get(self, key: str) -> bytes:
        url = self._object_url(key)
        with httpx.Client(timeout=60.0) as client:
            res = client.get(url, headers=self.headers)
            if res.status_code == 404:
                raise FileNotFoundError(key)
            if res.status_code >= 400:
                raise AppError(
                    f"Supabase storage download failed: {res.status_code}",
                    code="STORAGE_ERROR",
                    status_code=502,
                )
            return res.content

    def delete(self, key: str) -> None:
        safe = key.replace("..", "").lstrip("/")
        url = f"{self.base}/storage/v1/object/{self.bucket}"
        with httpx.Client(timeout=30.0) as client:
            res = client.request(
                "DELETE",
                url,
                headers={**self.headers, "Content-Type": "application/json"},
                json={"prefixes": [safe]},
            )
            # 404 / missing is fine for delete
            if res.status_code >= 400 and res.status_code != 404:
                raise AppError(
                    f"Supabase storage delete failed: {res.status_code}",
                    code="STORAGE_ERROR",
                    status_code=502,
                )

    def exists(self, key: str) -> bool:
        try:
            self.get(key)
            return True
        except FileNotFoundError:
            return False
        except AppError:
            return False


_storage: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _storage
    if _storage is None:
        settings = get_settings()
        if settings.storage_backend == "supabase":
            _storage = SupabaseStorage(settings)
        else:
            _storage = LocalStorage()
    return _storage


def reset_storage() -> None:
    global _storage
    _storage = None
