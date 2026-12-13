from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SAMPLE_OK = ROOT / "eval" / "samples" / "01_cloudstack_ok.pdf"
SAMPLE_WRONG_TOTAL = ROOT / "eval" / "samples" / "08_wrong_total.pdf"
SAMPLE_BAD_GSTIN = ROOT / "eval" / "samples" / "09_invalid_gstin.pdf"
SAMPLE_DUP = ROOT / "eval" / "samples" / "10_duplicate_of_01.pdf"


@pytest.fixture()
def app_client(tmp_path, monkeypatch):
    """Isolated app: FakeLLM, inline jobs, temp SQLite + storage."""
    db_path = tmp_path / "test.db"
    storage = tmp_path / "storage"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("STORAGE_DIR", str(storage))
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "none")
    monkeypatch.setenv("JOBS_MODE", "inline")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret")
    monkeypatch.setenv("ADMIN_TOKEN", "a" * 32)
    monkeypatch.setenv("LEADS_HASH_SALT", "test-leads-salt-16chars")
    monkeypatch.setenv("UPLOAD_RATE_PER_MINUTE", "100")
    monkeypatch.setenv("MAX_UPLOAD_MB", "10")
    monkeypatch.setenv("MAX_FILES_PER_REQUEST", "10")

    from app.core.config import get_settings
    from app.core.jobs import reset_job_runner
    from app.core.llm.factory import set_llm_provider
    from app.core.notify import FakeNotifier, reset_notifier, set_notifier
    from app.core.ratelimit import reset_rate_limiter
    from app.core.storage import reset_storage
    import app.core.db as dbmod

    get_settings.cache_clear()
    reset_job_runner()
    reset_storage()
    reset_rate_limiter()
    reset_notifier()
    set_llm_provider(None)
    dbmod._engine = None
    dbmod._SessionLocal = None

    fake_notifier = FakeNotifier()
    set_notifier(fake_notifier)

    from app.main import create_app

    application = create_app()
    application.state.fake_notifier = fake_notifier
    with TestClient(application) as client:
        client.fake_notifier = fake_notifier
        yield client

    get_settings.cache_clear()
    reset_job_runner()
    reset_storage()
    reset_rate_limiter()
    reset_notifier()
    set_llm_provider(None)
    dbmod._engine = None
    dbmod._SessionLocal = None


@pytest.fixture()
def auth_headers(app_client):
    res = app_client.post("/v1/demo/sessions")
    assert res.status_code == 200, res.text
    key = res.json()["api_key"]
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture()
def second_tenant_headers(app_client):
    res = app_client.post("/v1/demo/sessions")
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['api_key']}"}


def upload_pdf(client: TestClient, headers: dict, path: Path, name: str | None = None):
    data = path.read_bytes()
    filename = name or path.name
    return client.post(
        "/v1/invoices",
        headers=headers,
        files={"files": (filename, data, "application/pdf")},
    )
