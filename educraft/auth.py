from hashlib import scrypt, sha256
from hmac import compare_digest
from secrets import token_bytes, token_urlsafe
from time import time

from fastapi import Request, Response
from sqlalchemy import delete
from sqlalchemy.orm import Session

from .models import LoginSession


COOKIE = "educraft_session"
SESSION_SECONDS = 7 * 24 * 3600


def password_hash(password: str, salt: bytes) -> str:
    return scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, dklen=32, maxmem=64 * 1024**2).hex()


def encode_password(password: str) -> str:
    salt = token_bytes(16)
    return f"{salt.hex()}:{password_hash(password, salt)}"


def verify_password(password: str, encoded: str) -> bool:
    salt, digest = encoded.split(":", 1)
    return compare_digest(password_hash(password, bytes.fromhex(salt)), digest)


def token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def cookie_name(request: Request) -> str:
    # Separate concurrent local workspaces while retaining the first release's default-port session name.
    port = request.url.port
    return COOKIE if port in (None, 8765) else f"{COOKIE}_{port}"


def add_session(db: Session, request: Request, response: Response, account_id: int) -> None:
    token = token_urlsafe(32)
    now = int(time())
    cookie = cookie_name(request)
    previous = request.cookies.get(cookie)
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    if previous:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == token_digest(previous)))
    db.add(LoginSession(token_hash=token_digest(token), account_id=account_id, expires_at=now + SESSION_SECONDS))
    response.set_cookie(cookie, token, max_age=SESSION_SECONDS, secure=request.url.scheme == "https",
                        httponly=True, samesite="strict")
