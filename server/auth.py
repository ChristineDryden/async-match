from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from flask import jsonify, request

from server import db
from server.config import SESSION_HOURS

_COOKIE = "async_match_session"
_sessions: dict[str, tuple[str, datetime]] = {}


def _purge() -> None:
    now = datetime.now(timezone.utc)
    expired = [token for token, (_user, until) in _sessions.items() if until <= now]
    for token in expired:
        _sessions.pop(token, None)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, digest = stored.split("$", 2)
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return hmac.compare_digest(check, digest)


def issue_session(username: str) -> str:
    _purge()
    token = secrets.token_urlsafe(32)
    until = datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)
    _sessions[token] = (username, until)
    return token


def drop_session(token: str | None) -> None:
    if token:
        _sessions.pop(token, None)


def session_user(token: str | None) -> str | None:
    if not token:
        return None
    _purge()
    record = _sessions.get(token)
    if record is None:
        return None
    username, until = record
    if until <= datetime.now(timezone.utc):
        _sessions.pop(token, None)
        return None
    return username


def credentials_match(username: str, password: str) -> bool:
    row = db.find_user(username)
    if not row:
        return False
    return verify_password(password, row["password_hash"])


def current_user() -> str | None:
    return session_user(request.cookies.get(_COOKIE))


def require_login():
    if current_user():
        return None
    return jsonify({"error": "未登录"}), 401


def attach_session(response, token: str):
    response.set_cookie(
        _COOKIE,
        token,
        httponly=True,
        samesite="Lax",
        secure=os.environ.get("COOKIE_SECURE", "").lower() in {"1", "true", "yes"},
        max_age=SESSION_HOURS * 3600,
        path="/",
    )
    return response


def clear_session(response):
    response.delete_cookie(_COOKIE, path="/")
    return response
