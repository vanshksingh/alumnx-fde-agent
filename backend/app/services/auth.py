"""Authentication, guest session isolation, CSRF protection, and DB-backed rate limiting."""

from __future__ import annotations

import hashlib
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db_models import AuthSession, RateLimitBucket, User

_HASHER = PasswordHasher()  # Argon2id by default in argon2-cffi


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash:
        return False
    try:
        return _HASHER.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def ensure_seeded_admin(session: Session, settings: Settings | None = None) -> None:
    """Optionally seed an admin user from environment variables (never public registration)."""
    cfg = settings or get_settings()
    if not cfg.admin_email or not cfg.admin_password:
        return
    existing = session.execute(select(User).where(User.email == cfg.admin_email)).scalar_one_or_none()
    if existing is None:
        session.add(
            User(
                id=str(uuid.uuid4()),
                email=cfg.admin_email,
                display_name="Admin",
                password_hash=hash_password(cfg.admin_password),
                role="admin",
                is_guest=False,
                created_at=_utc_now(),
            )
        )


def create_user(
    session: Session,
    *,
    email: str,
    display_name: str,
    password: str,
) -> User:
    clean_email = email.strip().lower()
    if "@" not in clean_email or len(clean_email) < 5:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    existing = session.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    # Public registration strictly assigns role='user' (never admin)
    user = User(
        id=str(uuid.uuid4()),
        email=clean_email,
        display_name=(display_name or clean_email.split("@")[0]).strip()[:80] or "User",
        password_hash=hash_password(password),
        role="user",
        is_guest=False,
        created_at=_utc_now(),
    )
    session.add(user)
    session.flush()
    return user


def create_guest_user(session: Session, settings: Settings | None = None) -> User:
    cfg = settings or get_settings()
    now = _utc_now()
    short_id = secrets.token_hex(4)
    user = User(
        id=str(uuid.uuid4()),
        email=f"guest-{uuid.uuid4().hex}@guest.local",
        display_name=f"Guest {short_id.upper()}",
        password_hash="",
        role="guest",
        is_guest=True,
        created_at=now,
        expires_at=now + timedelta(hours=cfg.guest_session_ttl_hours),
    )
    session.add(user)
    session.flush()
    return user


def create_auth_session(
    session: Session,
    user: User,
    settings: Settings | None = None,
) -> tuple[str, AuthSession]:
    cfg = settings or get_settings()
    raw_token = secrets.token_urlsafe(32)
    ttl_hours = cfg.guest_session_ttl_hours if user.is_guest else cfg.session_ttl_hours
    now = _utc_now()
    auth_sess = AuthSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        created_at=now,
        expires_at=now + timedelta(hours=ttl_hours),
    )
    session.add(auth_sess)
    session.flush()
    return raw_token, auth_sess


def set_session_cookie(response: Response, raw_token: str, auth_sess: AuthSession, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    max_age = max(60, int((_ensure_utc(auth_sess.expires_at) - _utc_now()).total_seconds()))
    response.set_cookie(
        key=cfg.session_cookie_name,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        secure=cfg.secure_cookies,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    response.delete_cookie(
        key=cfg.session_cookie_name,
        httponly=True,
        secure=cfg.secure_cookies,
        samesite="lax",
        path="/",
    )


def verify_csrf_origin(request: Request, settings: Settings | None = None) -> None:
    """Validate Origin/Referer on state-changing requests to mitigate CSRF."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    cfg = settings or get_settings()
    origin = request.headers.get("origin") or ""
    if not origin:
        # Non-browser clients (curl/TestClient) or same-origin requests without Origin header
        return
    parsed = urlparse(origin)
    normalized = f"{parsed.scheme}://{parsed.netloc}".lower()
    allowed = {o.rstrip("/").lower() for o in cfg.cors_origins}
    req_host = request.headers.get("host", "").lower()
    if req_host:
        allowed.add(f"http://{req_host}")
        allowed.add(f"https://{req_host}")
    if normalized not in allowed:
        raise HTTPException(status_code=403, detail="Cross-origin request blocked.")


def get_current_user_optional(
    request: Request,
    session: Session,
    settings: Settings | None = None,
) -> tuple[User | None, AuthSession | None]:
    cfg = settings or get_settings()
    raw_token = request.cookies.get(cfg.session_cookie_name, "").strip()
    if not raw_token:
        return None, None
    token_hash = hash_session_token(raw_token)
    auth_sess = session.execute(
        select(AuthSession).where(AuthSession.token_hash == token_hash)
    ).scalar_one_or_none()
    if auth_sess is None or auth_sess.revoked_at is not None:
        return None, None
    now = _utc_now()
    if (_ensure_utc(auth_sess.expires_at) or now) <= now:
        return None, None
    user = session.execute(select(User).where(User.id == auth_sess.user_id)).scalar_one_or_none()
    if user is None:
        return None, None
    if user.expires_at and (_ensure_utc(user.expires_at) or now) <= now:
        return None, None
    return user, auth_sess


def require_user(
    request: Request,
    session: Session,
    settings: Settings | None = None,
) -> User:
    verify_csrf_origin(request, settings)
    user, _ = get_current_user_optional(request, session, settings)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in or continue as guest.")
    return user


def require_admin(
    request: Request,
    session: Session,
    settings: Settings | None = None,
) -> User:
    user = require_user(request, session, settings)
    if user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin privileges required for live analytics. View Demo Analytics instead.",
        )
    return user


def serialize_user(user: User, auth_sess: AuthSession | None = None) -> dict:
    return {
        "id": user.id,
        "email": user.email if not user.is_guest else "",
        "display_name": user.display_name,
        "role": user.role,
        "is_guest": user.is_guest,
        "expires_at": (_ensure_utc(auth_sess.expires_at) if auth_sess else _ensure_utc(user.expires_at)).isoformat()
        if (auth_sess or user.expires_at)
        else None,
    }


def check_rate_limit(
    session: Session,
    *,
    bucket_key: str,
    limit_per_minute: int,
    window_seconds: int = 60,
    detail: str | None = None,
) -> None:
    """Simple DB-backed fixed-window rate limiter safe across serverless instances."""
    if limit_per_minute <= 0:
        return
    now_window = int(time.time() // max(1, window_seconds))
    bucket = session.execute(
        select(RateLimitBucket).where(RateLimitBucket.key == bucket_key)
    ).scalar_one_or_none()
    if bucket is None:
        session.add(RateLimitBucket(key=bucket_key, window_start=now_window, count=1))
        session.flush()
        return
    if bucket.window_start != now_window:
        bucket.window_start = now_window
        bucket.count = 1
        session.flush()
        return
    if bucket.count >= limit_per_minute:
        raise HTTPException(
            status_code=429,
            detail=detail or "Rate limit exceeded. Please wait a moment and try again.",
        )
    bucket.count += 1
    session.flush()
