"""Экспорт спецификации интеграции без БД, запуска приложения и внутренних маршрутов."""
import json
from pathlib import Path

from fastapi import FastAPI

from .routes import router


def schema():
    api = FastAPI(title="AI Test 2 · REST API", version="1.0.0")
    api.include_router(router)
    return api.openapi()


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[4] / "docs" / "openapi-v1.json"
    path.write_text(json.dumps(schema(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
