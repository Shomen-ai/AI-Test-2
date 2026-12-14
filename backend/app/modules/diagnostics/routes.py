"""Снимок состояния текущего процесса. Одновременно выполняется одна диагностика."""
import threading
from anyio import to_thread

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from app.deps import admin_only
from .service import report

router = APIRouter(prefix="/api/admin", tags=["diagnostics"], dependencies=[Depends(admin_only)])
slot = threading.Lock()


@router.get("/diagnostics")
async def diagnostics(request: Request):
    if not slot.acquire(blocking=False):
        raise HTTPException(429, "Диагностика уже выполняется. Повторите запрос позже.")
    try:
        # Долгие проверки выполняются вне цикла событий, счётчики читаем в его потоке.
        data = await to_thread.run_sync(report)
        data["queues"] = request.app.state.queues.snapshot()
        return JSONResponse(data, headers={"Cache-Control": "no-store"})
    finally:
        slot.release()
