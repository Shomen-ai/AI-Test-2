"""Одна локальная GGUF-модель. Выбор весов и работа с ними сериализованы для одной GPU."""
import asyncio
import threading
from contextlib import aclosing

from app.core import config
from . import transport

_lock = threading.Lock()
_model = None
_active = None


def load_model(**options):
    # Отложенный импорт позволяет распознавать документы на машине без llama.cpp.
    from llama_cpp import Llama
    return Llama(**options)


def files():
    if not config.MODELS_DIR.is_dir():
        return {}
    return {p.name: p for p in sorted(config.MODELS_DIR.iterdir())
            if p.suffix.lower() == ".gguf" and p.is_file() and not p.is_symlink()}


def selected(settings):
    catalog = files()
    name = settings["model_name"] or next(iter(catalog), None)
    return name if name in catalog else None


def worker_available():
    return config.AI_LLM_MODE != "worker" or transport.status() is not None


def loaded_model():
    active = _active
    return active[0] if active else None


def list_models():
    if config.AI_LLM_MODE == "worker":
        current = (transport.status() or {}).get("loaded")
    else:
        current = loaded_model()
    return [{"name": name, "size_mb": round(p.stat().st_size/1_000_000),
             "loaded": current == name} for name,p in files().items()]


def _ensure(settings):
    """Вызывается только под блокировкой. У каждого запроса свой снимок настроек."""
    global _active, _model
    name = selected(settings)
    if name is None:
        raise RuntimeError("Нет выбранной модели")
    key = (name, settings["n_ctx"], settings["n_gpu_layers"])
    if _active != key:
        if _model is not None:
            _model.close()
            _model = _active = None
        _model = load_model(model_path=str(config.MODELS_DIR/name), n_ctx=key[1],
                            n_gpu_layers=key[2], verbose=False)
        _active = key
    return _model


def close():
    global _model, _active
    with _lock:
        if _model is not None:
            _model.close()
        _model = _active = None


async def tokenize(texts, settings):
    if config.AI_LLM_MODE == "worker":
        return await transport.tokenize(texts, settings)
    return await local_tokenize(texts, settings)


async def local_tokenize(texts, settings):
    def measure():
        with _lock:
            model = _ensure(settings)
            return [len(model.tokenize(t.encode(), add_bos=False, special=False)) for t in texts]
    return await asyncio.to_thread(measure)


async def stream_chat(messages, settings, *, max_tokens=None, temperature=None):
    # При остановке отдельного процесса вторую модель в процессе API не загружаем.
    generate = transport.stream_chat if config.AI_LLM_MODE == "worker" else local_stream_chat
    async with aclosing(generate(messages, settings, max_tokens=max_tokens, temperature=temperature)) as stream:
        async for part in stream:
            yield part


async def local_stream_chat(messages, settings, *, max_tokens=None, temperature=None):
    """Рабочий поток владеет моделью до конца генерации, включая отмену SSE."""
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()
    stop = threading.Event()

    def generate():
        try:
            with _lock:
                if stop.is_set():
                    return
                model = _ensure(settings)
                stream = model.create_chat_completion(
                    messages=messages, stream=True,
                    max_tokens=max_tokens or settings["max_tokens"],
                    temperature=settings["temperature"] if temperature is None else temperature,
                )
                for item in stream:
                    if stop.is_set():
                        break
                    content = item["choices"][0]["delta"].get("content")
                    if content:
                        loop.call_soon_threadsafe(queue.put_nowait, content)
        except Exception:
            loop.call_soon_threadsafe(queue.put_nowait, RuntimeError("Сбой локальной модели"))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    job = loop.run_in_executor(None, generate)
    try:
        while (item := await queue.get()) is not None:
            if isinstance(item, Exception):
                raise item
            yield item
    finally:
        stop.set()
        await asyncio.shield(job)


async def complete(messages, settings, **options):
    """Короткая служебная генерация для сжатия истории того же диалога."""
    return "".join([x async for x in stream_chat(messages, settings, **options)])
