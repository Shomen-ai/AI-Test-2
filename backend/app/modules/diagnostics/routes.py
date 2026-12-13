"""Снимок состояния текущего процесса. Одновременно выполняется одна диагностика."""
import threading

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from app.deps import admin_only
from .service import report

router = APIRouter(prefix="/api/admin", tags=["diagnostics"], dependencies=[Depends(admin_only)])
slot = threading.Lock()


@router.get("/diagnostics")
def diagnostics():
    if not slot.acquire(blocking=False):
        raise HTTPException(429, "Диагностика уже выполняется. Повторите запрос позже.")
    try:
        return JSONResponse(report(), headers={"Cache-Control": "no-store"})
    finally:
        slot.release()
