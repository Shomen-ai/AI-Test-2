"""Загрузка документа во временный файл и последовательный запуск PDFium и Tesseract."""
import tempfile

from anyio import to_thread
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.deps import current_user
from .recognize import EngineUnavailable, InvalidDocument, recognize
from .upload import store_upload

router = APIRouter(prefix="/api/ocr", tags=["ocr"])


@router.post("/{kind}")
async def process(kind: str, request: Request, user: dict = Depends(current_user)):
    if request.headers.get("content-type") != "application/octet-stream":
        return JSONResponse({"error": "Ожидается application/octet-stream."}, status_code=415)

    # Место определяется до загрузки. Целиком читаем только документ в работе.
    with request.app.state.queues.reserve("ocr") as turn:
        try:
            with await to_thread.run_sync(tempfile.TemporaryFile) as upload:
                error = await store_upload(request, upload)
                if error is not None:
                    return error
                await turn.wait(request.is_disconnected)
                # Доступ мог быть отозван во время передачи тела или ожидания.
                await to_thread.run_sync(current_user, "Bearer " + user["token"])
                data = await to_thread.run_sync(upload.read)
        except OSError:
            return JSONResponse({"error": "Временное хранилище OCR недоступно."}, status_code=503)

        try:
            result = await turn.run_sync(
                recognize, data, kind,
                request.query_params.get("force") == "1", request.query_params.get("preview") == "1",
            )
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        except EngineUnavailable as exc:
            return JSONResponse({"error": str(exc)}, status_code=503)
        except InvalidDocument as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
