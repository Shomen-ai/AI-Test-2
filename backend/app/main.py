"""Точка входа backend'а: FastAPI + статика собранного фронта."""
import os
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse

from .core import config, db
from .core.queues import QueueRegistry, ClientGone
from .inference import runtime
from .modules.jobs import routes as jobs
from .modules.jobs.service import JobManager
from .modules.jobs.store import JobStore
from .modules.auth import routes as auth
from .modules.chat import dialogs_routes, messages_routes, llm_routes
from .modules.diagnostics import routes as diagnostics
from .modules.settings import routes as settings
from .modules.ocr import routes as ocr


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Один экземпляр на процесс. Все модули, использующие один ресурс, делят его очередь.
    queues = QueueRegistry()
    for name in ("ocr", "llm", "contracts"):
        queues.register(name)
    app.state.queues = queues
    db.init_pool()
    try:
        path = config.JOBS_PATH or config.SQLITE_PATH.with_suffix(".jobs.sqlite")
        if path.resolve() == config.SQLITE_PATH.resolve() or path.resolve().is_relative_to(Path(config.FRONTEND_DIST).resolve()):
            raise ValueError("Для JOBS_PATH нужен отдельный файл вне каталога статики")
        app.state.jobs = JobManager(JobStore(path), queues)
        await app.state.jobs.start()
        try:
            yield
        finally:
            await app.state.jobs.close()
    finally:
        runtime.close()
        db.close_pool()


app = FastAPI(
    title="AI Test 2",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ClientGone)
async def client_gone(request, exc):
    return JSONResponse({"detail": "Клиент отключился"}, status_code=499)


# Единая точка подключения модулей. Маршруты регистрируются до раздачи Vue.
for module in (auth, dialogs_routes, messages_routes, llm_routes, settings, ocr, jobs, diagnostics):
    app.include_router(module.router)


@app.get("/api/health")
def health():
    return {"ok": True}


# После npm run build FastAPI отдаёт статику на том же порту. Vue использует маршруты с #.
if os.path.isdir(config.FRONTEND_DIST):
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="spa")
