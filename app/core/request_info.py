"""Request helpers — client IP behind reverse proxies."""

from __future__ import annotations

from fastapi import Request


def client_ip(request: Request) -> str:
    """Real visitor IP: prefer first X-Forwarded-For hop (Render / uvicorn --proxy-headers)."""
    forwarded = request.headers.get("x-forwarded-for") or request.headers.get("X-Forwarded-For")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def client_user_agent(request: Request) -> str:
    return request.headers.get("user-agent") or ""
