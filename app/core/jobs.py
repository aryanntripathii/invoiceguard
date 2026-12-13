from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class JobRunner(ABC):
    @abstractmethod
    def enqueue(self, fn: Callable[[], None], *, job_id: str | None = None) -> None: ...

    @abstractmethod
    def shutdown(self, wait: bool = True) -> None: ...


class InlineJobRunner(JobRunner):
    """Runs jobs synchronously — for tests."""

    def enqueue(self, fn: Callable[[], None], *, job_id: str | None = None) -> None:
        fn()

    def shutdown(self, wait: bool = True) -> None:
        return


class ThreadPoolJobRunner(JobRunner):
    def __init__(self, max_workers: int = 2):
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ig-job")
        self._lock = threading.Lock()

    def enqueue(self, fn: Callable[[], None], *, job_id: str | None = None) -> None:
        def _wrap() -> None:
            try:
                fn()
            except Exception:
                logger.exception("Background job failed", extra={"action": "job_failed", "invoice_id": job_id})

        self._pool.submit(_wrap)

    def shutdown(self, wait: bool = True) -> None:
        self._pool.shutdown(wait=wait, cancel_futures=False)


_runner: JobRunner | None = None


def get_job_runner() -> JobRunner:
    global _runner
    if _runner is None:
        settings = get_settings()
        if settings.jobs_mode == "inline":
            _runner = InlineJobRunner()
        else:
            _runner = ThreadPoolJobRunner()
    return _runner


def reset_job_runner() -> None:
    global _runner
    if _runner is not None:
        _runner.shutdown(wait=False)
    _runner = None


def with_retries(fn: Callable[[], None], *, attempts: int, base_delay: float = 1.0) -> None:
    """Execute fn with exponential backoff on transient failures.

    Permanent failures should raise a non-retryable exception subclass or set
    attempts-exhausted handling in the caller.
    """
    last_exc: Exception | None = None
    for i in range(1, attempts + 1):
        try:
            fn()
            return
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if i >= attempts:
                break
            time.sleep(base_delay * (2 ** (i - 1)))
    assert last_exc is not None
    raise last_exc
