from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import re
import secrets
import time
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
import jwt

from app.core.config import settings

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_password_hasher = PasswordHasher()

# In-memory revoked token JTIs mapped to expiration epoch seconds.
_revoked_tokens: dict[str, float] = {}

# In-memory failed login timestamps keyed by rate-limit key.
_failed_login_attempts: dict[str, deque[float]] = defaultdict(deque)


def normalize_email(email: str) -> str:
    """Trim and lowercase email, raising ValueError if format is invalid."""
    normalized = email.strip().lower()
    if not EMAIL_REGEX.match(normalized):
        raise ValueError("Invalid email address format.")
    return normalized


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(
    user_id: str,
    role: str,
    expires_delta: timedelta | None = None,
) -> tuple[str, str, int]:
    """
    Create a short-lived signed JWT access token.
    Returns (encoded_token, jti, expires_in_seconds).
    """
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    exp = now + delta
    jti = str(uuid4())
    payload = {
        "sub": user_id,
        "role": role,
        "jti": jti,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return token, jti, max(int(delta.total_seconds()), 1)


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT access token, checking revocation."""
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
    if payload.get("type") != "access" or not payload.get("sub") or not payload.get("jti"):
        raise jwt.InvalidTokenError("Invalid token claims.")

    _prune_revoked_tokens()
    if payload["jti"] in _revoked_tokens:
        raise jwt.InvalidTokenError("Token has been revoked.")

    return payload


def revoke_token(jti: str, exp_timestamp: float | None = None) -> None:
    """Revoke a token JTI until its natural expiration."""
    _prune_revoked_tokens()
    expiry = exp_timestamp or (
        time.time() + settings.access_token_expire_minutes * 60
    )
    _revoked_tokens[jti] = expiry


def _prune_revoked_tokens() -> None:
    now = time.time()
    expired = [jti for jti, exp in _revoked_tokens.items() if exp <= now]
    for jti in expired:
        _revoked_tokens.pop(jti, None)


def generate_csrf_token() -> str:
    """Generate a random CSRF token for double-submit cookie protection."""
    return secrets.token_urlsafe(32)


def is_login_rate_limited(key: str) -> bool:
    """Return True if failed attempts within the configured window exceed the limit."""
    now = time.time()
    window_start = now - settings.login_rate_limit_window_seconds
    attempts = _failed_login_attempts[key]
    while attempts and attempts[0] < window_start:
        attempts.popleft()
    return len(attempts) >= settings.login_rate_limit_attempts


def record_failed_login(key: str) -> None:
    """Record a failed login timestamp for rate limiting."""
    _failed_login_attempts[key].append(time.time())


def clear_failed_logins(key: str) -> None:
    """Clear failed login history on successful authentication."""
    _failed_login_attempts.pop(key, None)


def reset_security_state() -> None:
    """Clear in-memory rate-limit and revocation state (for tests)."""
    _revoked_tokens.clear()
    _failed_login_attempts.clear()
