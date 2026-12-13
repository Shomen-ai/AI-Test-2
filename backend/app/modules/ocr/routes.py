"""Авторизованная загрузка одного документа. PDFium работает строго последовательно."""
import asyncio
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.deps import current_user
from .recognize import EngineUnavailable, InvalidDocument, LIMIT_BYTES, recognize

router = APIRouter(prefix="/api/ocr", tags=["ocr"], dependencies=[Depends(current_user)])
slot = asyncio.Lock()


def worker_finished(job):
    # При разрыве HTTP-соединения обработчик PDF ещё может работать. Слот освобождает сам поток.
    slot.release()
    if not job.cancelled():
        job.exception()


@router.post("/{kind}")
async def process(request: Request):
    if slot.locked():
        return JSONResponse({"error": "Сервис занят. Повторите после завершения проверки."}, status_code=429)
    if request.headers.get("content-type") != "application/octet-stream":
        return JSONResponse({"error": "Ожидается application/octet-stream."}, status_code=415)
    await slot.acquire()
    job = None
    try:
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > LIMIT_BYTES:
                return JSONResponse({"error": "Файл превышает 20 МиБ."}, status_code=413)
            data.extend(chunk)
        try:
            job = asyncio.get_running_loop().run_in_executor(
                None, recognize, bytes(data), request.path_params["kind"],
                request.query_params.get("force") == "1", request.query_params.get("preview") == "1")
            job.add_done_callback(worker_finished)
            result = await asyncio.shield(job)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        except EngineUnavailable as exc:
            return JSONResponse({"error": str(exc)}, status_code=503)
        except InvalidDocument as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
    finally:
        if job is None:
            slot.release()
