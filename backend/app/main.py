"""Точка входа backend'а: FastAPI + статика собранного фронта."""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .core import config, db
from .inference import runtime
from .modules.auth import routes as auth
from .modules.chat import dialogs_routes, messages_routes, llm_routes
from .modules.diagnostics import routes as diagnostics
from .modules.settings import routes as settings
from .modules.ocr import routes as ocr


@asynccontextmanager
async def lifespan(app: FastAPI):
    # пул поднимаем один раз на процесс; init_oracle_client внутри —
    # операция разовая и повторного вызова не терпит
    db.init_pool()
    try:
        yield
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

# Единая точка подключения модулей. Маршруты регистрируются до раздачи Vue.
for module in (auth, dialogs_routes, messages_routes, llm_routes, settings, ocr, diagnostics):
    app.include_router(module.router)


@app.get("/api/health")
def health():
    return {"ok": True}


# После npm run build FastAPI отдаёт статику на том же порту. Vue использует маршруты с #.
if os.path.isdir(config.FRONTEND_DIST):
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="spa")
