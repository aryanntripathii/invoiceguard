"""Security: 422 handler never echoes posted input values."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.security


def test_422_does_not_echo_posted_secret_value(app_client, auth_headers):
    sentinel = "SUPER_SECRET_PAYLOAD_VALUE_9f3a"
    # Reject body requires a string reason — send wrong type to trigger 422
    res = app_client.post(
        "/v1/invoices/00000000-0000-0000-0000-000000000001/reject",
        headers={**auth_headers, "Content-Type": "application/json"},
        json={"reason": {"nested": sentinel}},  # should be str → validation error
    )
    assert res.status_code == 422
    body = res.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["message"] == "Invalid request"
    assert "details" in body["error"]
    dumped = str(body)
    assert sentinel not in dumped
    assert '"input"' not in dumped
    assert "'input'" not in dumped
    for detail in body["error"]["details"]:
        assert set(detail.keys()) <= {"loc", "msg", "type"}
        assert "input" not in detail
        assert "ctx" not in detail
