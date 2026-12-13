"""Только администратор может читать каталог моделей и менять параметры своего входа."""
from fastapi import APIRouter, Depends, HTTPException
from app.deps import admin_only
from app.inference import runtime
from . import service as settings
from .schemas import SettingsOut, SettingsPatch, SettingInfo

router = APIRouter(prefix="/api/admin", tags=["settings"], dependencies=[Depends(admin_only)])


@router.get("/settings", response_model=SettingsOut)
def read(user: dict = Depends(admin_only)):
    spec = [SettingInfo(key=k, title=s.title, cold=s.cold) for k,s in settings.SPEC.items()]
    return SettingsOut(values=settings.for_session(user), spec=spec)


@router.put("/settings", response_model=SettingsOut)
def update(body: SettingsPatch, user: dict = Depends(admin_only)):
    if body.model_name and body.model_name not in runtime.files():
        raise HTTPException(422, "Выберите установленную модель из списка")
    settings.save(user, body.model_dump(exclude_none=True))
    return read(user)


@router.get("/models")
def models():
    return {"models": runtime.list_models()}
