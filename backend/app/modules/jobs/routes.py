"""REST API v1. Принятое задание продолжает работу после отключения клиента."""
import hashlib
import json
import tempfile
from typing import Literal

from anyio import to_thread
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse

from app.modules.ocr.upload import store_upload
from .access import principal
from .schemas import (ContractRequest, GenerationRequest, Job, JobList,
                      OcrResult, ContractResult, GenerationResult)


def no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/v1", tags=["jobs"], dependencies=[Depends(no_cache)],
                   responses={401: {"description": "Нет действующего ключа или сессии"}})
ACCEPTED = {
    202: {"description": "Задание принято или найдено по ключу повтора",
          "headers": {"Location": {"description": "Путь к статусу", "schema": {"type": "string"}}}},
    409: {"description": "Ключ использован для другого запроса или источник не готов"},
    503: {"description": "Хранилище недоступно"},
}
NOT_FOUND = {404: {"description": "Задание не найдено у владельца"}}

IDEMPOTENCY = Header(None, alias="Idempotency-Key", max_length=128, pattern=r"^[!-~]+$")


async def submit(request, response, owner, key, kind, params, upload=None):
    signature = json.dumps([kind, params], sort_keys=True, ensure_ascii=False).encode()
    digest = hashlib.sha256(signature)
    if upload is not None:
        await to_thread.run_sync(hashlib.file_digest, upload, lambda: digest)
        await to_thread.run_sync(upload.seek, 0)
    key_hash = hashlib.sha256(key.encode()).hexdigest() if key else None
    job = await request.app.state.jobs.submit(owner, kind, params, key_hash, digest.hexdigest(), upload)
    response.headers["Location"] = "/api/v1/jobs/" + job["id"]
    return job


@router.post("/ocr/jobs", status_code=202, response_model=Job,
             responses={**ACCEPTED, 408: {"description": "Время загрузки истекло"},
                        413: {"description": "Файл больше 20 МиБ"},
                        415: {"description": "Ожидается application/octet-stream"}}, openapi_extra={
    "requestBody": {"required": True, "content": {
        "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}})
async def recognize_file(request: Request, response: Response,
                         kind: Literal["pdf", "docx", "png", "jpg", "jpeg"],
                         force: bool = False, preview: bool = False,
                         owner: str = Depends(principal), key: str | None = IDEMPOTENCY):
    """Тело запроса содержит байты одного файла, без multipart."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/octet-stream":
        raise HTTPException(415, "Ожидается application/octet-stream")
    try:
        with await to_thread.run_sync(tempfile.TemporaryFile) as upload:
            error = await store_upload(request, upload)
            if error is not None:
                return error
            params = dict(kind=kind, force=force, preview=preview)
            return await submit(request, response, owner, key, "ocr", params, upload)
    except OSError as exc:
        raise HTTPException(503, "Хранилище загрузок недоступно") from exc


@router.post("/contracts/jobs", status_code=202, response_model=Job, responses={**ACCEPTED, **NOT_FOUND})
async def compare(request: Request, response: Response, body: ContractRequest,
                  owner: str = Depends(principal), key: str | None = IDEMPOTENCY):
    """Проверить комплект по ID уже распознанных документов владельца."""
    return await submit(request, response, owner, key, "contracts", body.model_dump())


@router.post("/llm/jobs", status_code=202, response_model=Job, responses=ACCEPTED)
async def generate(request: Request, response: Response, body: GenerationRequest,
                   owner: str = Depends(principal), key: str | None = IDEMPOTENCY):
    """Разовая локальная генерация без сохранения в истории чата."""
    return await submit(request, response, owner, key, "llm", body.model_dump())


@router.get("/jobs", response_model=JobList)
def history(request: Request, owner: str = Depends(principal),
            limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0, le=2**63-1)):
    return {"items": request.app.state.jobs.store.recent(owner, limit, offset)}


@router.get("/jobs/{job_id}", response_model=Job, responses=NOT_FOUND)
def status(request: Request, job_id: str, owner: str = Depends(principal)):
    return request.app.state.jobs.store.status(owner, job_id)


@router.get("/jobs/{job_id}/result", response_model=OcrResult | ContractResult | GenerationResult,
            response_model_exclude_unset=True, responses={**NOT_FOUND,
    200: {"content": {"text/markdown": {"schema": {"type": "string"}}}},
    409: {"description": "Нет успешного результата"}})
def result(request: Request, job_id: str, format: Literal["json", "markdown"] = "json",
           owner: str = Depends(principal)):
    data = request.app.state.jobs.store.result(owner, job_id)
    if format == "markdown":
        return PlainTextResponse(data["markdown"], media_type="text/markdown", headers={
            "Content-Disposition": f'attachment; filename="{job_id}.md"', "Cache-Control": "no-store"})
    return data


@router.delete("/jobs/{job_id}", response_model=dict[str, bool],
               responses={**NOT_FOUND, 409: {"description": "Задание выполняется или используется"}})
def delete(request: Request, job_id: str, owner: str = Depends(principal)):
    request.app.state.jobs.store.delete(owner, job_id)
    return {"ok": True}
