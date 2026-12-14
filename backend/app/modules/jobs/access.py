"""Владельца задания определяет только сервер по ключу сервиса или действующей сессии."""
import hashlib
import hmac

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core import config
from app.deps import current_user


def principal(auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False))) -> str:
    if auth:
        token = auth.credentials
        if token.startswith("svc_"):
            digest = hashlib.sha256(token.encode()).hexdigest()
            for name, saved in config.SERVICE_KEY_HASHES.items():
                if hmac.compare_digest(digest, saved):
                    return "service:" + name
        # Случайный токен сессии тоже может начинаться на svc_.
        user = current_user("Bearer " + token)
        return f"user:{config.DB_DRIVER}:{user['id']}:{user['username']}"
    raise HTTPException(401, "Требуется ключ сервиса или действующая сессия",
                        headers={"WWW-Authenticate": "Bearer"})
