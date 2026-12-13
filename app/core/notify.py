"""Outbound lead notifications — never log email / IP in plain text."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class LeadNotifyPayload:
    product: str
    email: str
    company: str | None
    role: str | None
    use_case: str | None
    source_page: str | None
    created_at: datetime
    lead_id: str


def format_lead_message(payload: LeadNotifyPayload) -> str:
    when = payload.created_at
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    ist = when.astimezone(IST).strftime("%Y-%m-%d %H:%M IST")
    lines = [
        f"New lead — {payload.product}",
        f"Email: {payload.email}",
        f"Company: {payload.company or '—'}",
        f"Role: {payload.role or '—'}",
        f"Use case: {payload.use_case or '—'}",
        f"Source page: {payload.source_page or '—'}",
        f"Time: {ist}",
    ]
    return "\n".join(lines)


class Notifier(ABC):
    @abstractmethod
    def notify_lead(self, payload: LeadNotifyPayload) -> None: ...


class NullNotifier(Notifier):
    def notify_lead(self, payload: LeadNotifyPayload) -> None:
        return


class FakeNotifier(Notifier):
    """Test double — records payloads without sending."""

    def __init__(self) -> None:
        self.leads: list[LeadNotifyPayload] = []
        self.fail_next = False

    def notify_lead(self, payload: LeadNotifyPayload) -> None:
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("fake notifier failure")
        self.leads.append(payload)

    def reset(self) -> None:
        self.leads.clear()
        self.fail_next = False


class TelegramNotifier(Notifier):
    def __init__(self, bot_token: str, chat_id: str) -> None:
        self._token = bot_token
        self._chat_id = chat_id

    def notify_lead(self, payload: LeadNotifyPayload) -> None:
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        text = format_lead_message(payload)
        with httpx.Client(timeout=10.0) as client:
            res = client.post(url, json={"chat_id": self._chat_id, "text": text})
            res.raise_for_status()


class EmailNotifier(Notifier):
    """Optional Resend email notify."""

    def __init__(self, api_key: str, to_addr: str, from_addr: str = "InvoiceGuard <onboarding@resend.dev>") -> None:
        self._api_key = api_key
        self._to = to_addr
        self._from = from_addr

    def notify_lead(self, payload: LeadNotifyPayload) -> None:
        body = format_lead_message(payload)
        with httpx.Client(timeout=10.0) as client:
            res = client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "from": self._from,
                    "to": [self._to],
                    "subject": f"New lead — {payload.product}",
                    "text": body,
                },
            )
            res.raise_for_status()


class MultiNotifier(Notifier):
    def __init__(self, notifiers: list[Notifier]) -> None:
        self._notifiers = notifiers

    def notify_lead(self, payload: LeadNotifyPayload) -> None:
        errors: list[Exception] = []
        for n in self._notifiers:
            try:
                n.notify_lead(payload)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        if errors and len(errors) == len(self._notifiers):
            raise errors[0]


_notifier: Notifier | None = None


def build_notifier_from_settings() -> Notifier:
    settings = get_settings()
    parts: list[Notifier] = []
    if settings.notify_telegram_bot_token and settings.notify_telegram_chat_id:
        parts.append(
            TelegramNotifier(settings.notify_telegram_bot_token, settings.notify_telegram_chat_id)
        )
    if settings.resend_api_key and settings.notify_email_to:
        parts.append(EmailNotifier(settings.resend_api_key, settings.notify_email_to))
    if not parts:
        return NullNotifier()
    if len(parts) == 1:
        return parts[0]
    return MultiNotifier(parts)


def get_notifier() -> Notifier:
    global _notifier
    if _notifier is None:
        _notifier = build_notifier_from_settings()
    return _notifier


def set_notifier(notifier: Notifier | None) -> None:
    global _notifier
    _notifier = notifier


def reset_notifier() -> None:
    global _notifier
    _notifier = None


def enqueue_lead_notify(payload: LeadNotifyPayload) -> None:
    """Fire-and-forget; never fails the HTTP request. Does not log email."""
    from app.core.jobs import get_job_runner

    lead_id = payload.lead_id

    def _run() -> None:
        try:
            get_notifier().notify_lead(payload)
        except Exception:
            logger.exception(
                "Lead notification failed",
                extra={"action": "lead_notify_failed", "lead_id": lead_id},
            )

    get_job_runner().enqueue(_run, job_id=f"lead-notify-{lead_id}")
