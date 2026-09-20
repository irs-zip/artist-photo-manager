from __future__ import annotations

import hmac
import secrets
import threading
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import HTTPException, Request

_hasher = PasswordHasher()
_failed: dict[str, list[float]] = {}
_lock = threading.Lock()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


def validate_csrf(request: Request, supplied: str | None) -> None:
    expected = request.session.get("csrf", "")
    if not supplied or not expected or not hmac.compare_digest(expected, supplied):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")


def require_login(request: Request) -> None:
    if request.session.get("authenticated") is not True:
        raise HTTPException(status_code=401, detail="Authentication required")


def login_allowed(client: str) -> bool:
    cutoff = time.monotonic() - 300
    with _lock:
        attempts = [value for value in _failed.get(client, []) if value >= cutoff]
        _failed[client] = attempts
        return len(attempts) < 8


def record_failed_login(client: str) -> None:
    with _lock:
        _failed.setdefault(client, []).append(time.monotonic())


def clear_failed_logins(client: str) -> None:
    with _lock:
        _failed.pop(client, None)

