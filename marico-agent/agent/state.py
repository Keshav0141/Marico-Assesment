"""Signed call-state tokens, so a call survives being served by different serverless instances.

The browser holds the token between turns and sends it back. The token is compressed and
HMAC-signed with a server-side secret, so a client cannot alter the order, identity status or
conversation it carries.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import zlib


def _secret() -> bytes:
    explicit = os.environ.get("SESSION_SECRET")
    if explicit:
        return explicit.encode()
    # Stable across instances of one deployment: derived from the configured provider keys.
    material = "|".join(os.environ.get(k, "") for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "ANTHROPIC_API_KEY"))
    return hashlib.sha256(("marico-call-state|" + material).encode()).digest()


def pack(agent) -> str | None:
    if not hasattr(agent, "to_dict"):
        return None  # e.g. the scripted fake: kept in memory only
    raw = zlib.compress(json.dumps(agent.to_dict(), ensure_ascii=False, default=str).encode(), 9)
    body = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    sig = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{body}.{sig}"


def unpack(token: str, store):
    from .llm import CompatAgent
    body, _, sig = token.rpartition(".")
    expected = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()[:32]
    if not body or not hmac.compare_digest(sig, expected):
        raise ValueError("Call state token is invalid or was modified")
    d = json.loads(zlib.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))))
    if d.get("kind") != "compat":
        raise ValueError("Unsupported call state")
    return CompatAgent.from_dict(store, d)
