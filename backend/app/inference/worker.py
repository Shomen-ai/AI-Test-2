"""Отдельный процесс llama.cpp для Windows. Из backend запускается python -m app.inference.worker."""
import hmac
import json
import re
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import runtime, transport


def check_dependencies():
    # Ошибка загрузки DLL обнаруживается сразу, до приёма конфиденциальных запросов.
    from llama_cpp import Llama  # noqa: F401


@asynccontextmanager
async def lifespan(app):
    check_dependencies()
    app.state.secret = transport.key(create=True)
    try:
        yield
    finally:
        runtime.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


async def authorize(request: Request):
    value = request.headers.get("authorization", "").encode("latin-1")
    if not hmac.compare_digest(value, b"Bearer " + request.app.state.secret):
        raise HTTPException(401, "Требуется ключ процесса модели")


class ModelSettings(BaseModel):
    model_name: str
    n_ctx: int = Field(ge=512, le=131072)
    n_gpu_layers: int = Field(ge=-1, le=999)


class Tokenize(ModelSettings):
    texts: list[str]


class Message(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str


class Chat(ModelSettings):
    messages: list[Message]
    max_tokens: int = Field(ge=1, le=8192)
    temperature: float = Field(ge=0, le=2)


@app.get("/health")
async def health(request: Request):
    nonce = request.headers.get("X-LLM-Challenge", "")
    client = request.headers.get("X-LLM-Client", "")
    if (not re.fullmatch(r"[a-f0-9]{32}", nonce) or not re.fullmatch(r"[a-f0-9]{64}", client)
            or not hmac.compare_digest(client, transport.proof(app.state.secret, "client:" + nonce))):
        return {"ok": True}
    return {"ok": True, "proof": transport.proof(app.state.secret, nonce),
            "loaded": runtime.loaded_model()}


@app.post("/tokenize", dependencies=[Depends(authorize)])
async def tokenize(body: Tokenize):
    try:
        counts = await runtime.local_tokenize(body.texts, body.model_dump(exclude={"texts"}))
        return {"counts": counts}
    except Exception:
        raise HTTPException(503, "Не удалось выполнить токенизацию") from None


@app.post("/chat", dependencies=[Depends(authorize)])
async def chat(body: Chat):
    data = body.model_dump()
    messages = data.pop("messages")

    async def generate():
        try:
            async for delta in runtime.local_stream_chat(messages, data):
                yield json.dumps({"delta": delta}, ensure_ascii=False) + "\n"
            yield '{"done":true}\n'
        except Exception:
            yield '{"error":true}\n'

    return StreamingResponse(generate(), media_type="application/x-ndjson")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=transport.HOST, port=transport.PORT, access_log=False, proxy_headers=False)
