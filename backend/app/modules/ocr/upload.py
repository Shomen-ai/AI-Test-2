"""Общие правила приёма одного файла для интерактивного OCR и REST v1."""
import asyncio

from anyio import to_thread
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

from app.core.queues import ClientGone
from .recognize import LIMIT_BYTES


async def store_upload(request: Request, upload):
    size = 0
    try:
        async with asyncio.timeout(60):
            async for chunk in request.stream():
                size += len(chunk)
                if size > LIMIT_BYTES:
                    return JSONResponse({"error": "Файл превышает 20 МиБ."}, status_code=413)
                if chunk:
                    await to_thread.run_sync(upload.write, chunk)
            await to_thread.run_sync(upload.seek, 0)
    except TimeoutError:
        return JSONResponse({"error": "Истекло время загрузки файла."}, status_code=408)
    except ClientDisconnect as exc:
        raise ClientGone from exc
