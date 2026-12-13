"""Статус модели текущей сессии, без настроек или каталога других пользователей."""
from fastapi import APIRouter, Depends
from app.deps import current_user
from app.inference import runtime
from app.modules.settings import service as settings
from . import thinking

router = APIRouter(prefix="/api/llm", tags=["chat"])


@router.get("/health")
def health(user: dict = Depends(current_user)):
    values = settings.for_session(user)
    name = runtime.selected(values)
    return {"ok": bool(name), "loaded": name,
            "thinking_supported": thinking.supports(name, values),
            "thinking_default": values["thinking_enabled"]}
