from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from services import app_database


SESSION_SECONDS = 30 * 24 * 60 * 60

# scrypt com ~32 MB por hash (N=2^15, r=8).
_N, _R, _P = 2**15, 8, 1
_MAXMEM = 64 * 1024 * 1024


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _N, _R, _P)
    encoded = [base64.b64encode(item).decode() for item in (salt, digest)]
    return f"scrypt${_N}${_R}${_P}${encoded[0]}${encoded[1]}"


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    candidate = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    return hmac.compare_digest(candidate, base64.b64decode(digest))


# Usado quando o email nao existe, para o tempo de resposta nao revelar isso.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(account_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    app_database.create_session(
        _hash_token(token), account_id, now + SESSION_SECONDS, now
    )
    return token


_bearer = HTTPBearer(auto_error=False)


def session_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    if credentials is None:
        raise HTTPException(401, "Faca login para continuar.")
    return credentials.credentials


def current_account(token: str = Depends(session_token)) -> dict:
    account = app_database.find_account_by_session(
        _hash_token(token), int(time.time())
    )
    if account is None:
        raise HTTPException(401, "Sessao expirada. Entre novamente.")
    return account


def end_session(token: str) -> None:
    app_database.delete_session(_hash_token(token))


class RateLimiter:
    """Janela deslizante em memoria (suficiente para uma unica instancia)."""

    def __init__(self, limit: int, seconds: int) -> None:
        self.limit = limit
        self.seconds = seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 10_000:
                self._hits = {
                    k: v for k, v in self._hits.items() if v[-1] > now - self.seconds
                }
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self.seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                raise HTTPException(
                    429, "Muitas tentativas. Aguarde alguns minutos e tente de novo."
                )
            hits.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


login_limiter = RateLimiter(limit=10, seconds=15 * 60)
register_limiter = RateLimiter(limit=30, seconds=60 * 60)
agent_limiter = RateLimiter(limit=30, seconds=60 * 60)
