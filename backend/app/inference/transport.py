"""Локальный протокол LLM. Перед отправкой текста проверяем, что порт занят нашим процессом."""
import hmac
import json
import os
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from app.core import config

HOST, PORT = "127.0.0.1", 8001
URL = f"http://{HOST}:{PORT}"
UNAVAILABLE = "Нет связи с процессом локальной модели. Проверьте запуск нейронки."


def key_file():
    path = config.ROOT / "data" / "llm-worker.key"
    if path.is_symlink() or path.resolve().is_relative_to(Path(config.FRONTEND_DIST).resolve()):
        raise RuntimeError("Закройте доступ к файлу ключа из каталога статики")
    return path


def key(create=False):
    """Только worker создаёт секрет. Права Windows задаёт ACL каталога backend/data."""
    path = key_file()
    if create:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as file:
                file.write(secrets.token_hex(32).encode("ascii"))
    value = path.read_bytes()
    if not re.fullmatch(b"[a-f0-9]{64}", value):
        raise RuntimeError("Проверьте файл ключа процесса модели")
    return value


def proof(secret, nonce):
    return hmac.digest(secret, nonce.encode("ascii"), "sha256").hex()


def _challenge(secret, nonce):
    # Имя загруженной модели доступно только второму участнику с общим секретом.
    return {"X-LLM-Challenge": nonce, "X-LLM-Client": proof(secret, "client:" + nonce)}


def _verify(response, secret, nonce):
    if response.status_code != 200:
        raise RuntimeError(UNAVAILABLE)
    data = response.json()
    if not isinstance(data, dict) or data.get("proof") != proof(secret, nonce):
        raise RuntimeError(UNAVAILABLE)
    return data


def _connection():
    return dict(base_url=URL, trust_env=False, follow_redirects=False)


def status():
    """Вызывается только в синхронных обработчиках или в pool, без блокировки GPU."""
    try:
        secret = key()
        nonce = secrets.token_hex(16)
        with httpx.Client(timeout=1, **_connection()) as client:
            response = client.get("/health", headers=_challenge(secret, nonce))
            return _verify(response, secret, nonce)
    except (OSError, ValueError, RuntimeError, httpx.HTTPError):
        return None


@asynccontextmanager
async def _verified_client():
    # Локальная генерация может долго загружать веса. Прерывание запроса закрывает соединение.
    try:
        secret = key()
        nonce = secrets.token_hex(16)
        async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=1), **_connection()) as client:
            response = await client.get("/health", headers=_challenge(secret, nonce), timeout=1)
            _verify(response, secret, nonce)
            client.headers["Authorization"] = "Bearer " + secret.decode("ascii")
            yield client
    except (OSError, ValueError, httpx.HTTPError) as exc:
        raise RuntimeError(UNAVAILABLE) from exc


def _parameters(settings):
    # Пароли, сессии, системные параметры и настройки других пользователей здесь не нужны.
    return {field: settings[field] for field in ("model_name", "n_gpu_layers", "n_ctx")}


async def tokenize(texts, settings):
    async with _verified_client() as client:
        response = await client.post("/tokenize", json={**_parameters(settings), "texts": texts})
        response.raise_for_status()
        return response.json()["counts"]


async def stream_chat(messages, settings, *, max_tokens=None, temperature=None):
    payload = {**_parameters(settings), "messages": messages,
               "max_tokens": max_tokens or settings["max_tokens"],
               "temperature": settings["temperature"] if temperature is None else temperature}
    async with _verified_client() as client:
        async with client.stream("POST", "/chat", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                item = json.loads(line)
                if item.get("done") is True:
                    return
                if "delta" not in item:
                    break
                yield item["delta"]
    # Закрытие соединения без маркера done означает прерванную генерацию.
    raise RuntimeError("Процесс модели не завершил ответ")
