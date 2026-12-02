"""FastAPI dependencies: authentication, permission checks, rate limiting."""
import time
from collections import defaultdict, deque

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models import User

bearer = HTTPBearer(auto_error=False)


def user_from_token(db: Session, token: str) -> User | None:
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        return None
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        return None
    return user


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required")
    user = user_from_token(db, creds.credentials)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired or invalid. Please sign in again.")
    return user


def require(*permissions: str, any_of: bool = False):
    """Dependency factory: the user must hold all (or any) of the given permissions."""

    def checker(user: User = Depends(get_current_user)) -> User:
        held = user.permission_keys
        ok = any(p in held for p in permissions) if any_of else all(p in held for p in permissions)
        if not ok:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to do this.")
        return user

    return checker


class RateLimiter:
    """Simple in-memory sliding-window limiter (per process). Use Redis or the gateway in production."""

    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str, limit: int, window: float = 60.0) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Please wait a moment and try again.")
        q.append(now)


limiter = RateLimiter()


def rate_limit(bucket: str, limit_attr: str = "rate_limit_per_minute"):
    def dep(request: Request) -> None:
        limit = getattr(get_settings(), limit_attr)
        ident = request.headers.get("authorization", "")[-24:] or (request.client.host if request.client else "anon")
        limiter.check(f"{bucket}:{ident}", limit)

    return dep


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""
