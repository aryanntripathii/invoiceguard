from __future__ import annotations

from app.core.errors import InvalidTransitionError

# Canonical statuses
QUEUED = "queued"
EXTRACTING = "extracting"
NEEDS_REVIEW = "needs_review"
VALIDATED = "validated"
APPROVED = "approved"
REJECTED = "rejected"
FAILED = "failed"

ALLOWED: dict[str, set[str]] = {
    QUEUED: {EXTRACTING},
    EXTRACTING: {NEEDS_REVIEW, VALIDATED, APPROVED, FAILED},
    NEEDS_REVIEW: {APPROVED, REJECTED},
    VALIDATED: {APPROVED, REJECTED},
    FAILED: {QUEUED},  # retry
    APPROVED: set(),
    REJECTED: set(),
}


def assert_transition(old: str, new: str) -> None:
    allowed = ALLOWED.get(old, set())
    if new not in allowed:
        raise InvalidTransitionError(f"Cannot transition from {old} to {new}")
