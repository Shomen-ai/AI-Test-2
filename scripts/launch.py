"""Запуск API или модели из одного проекта. Для модели разрешено своё окружение Python."""
import os
from pathlib import Path
import subprocess
import sys

from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def command(component):
    env = os.environ.copy()
    if component == "backend":
        env["AI_LLM_MODE"] = "worker"
        return [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                "--port", "8000", "--workers", "1"], env

    if component != "llm":
        raise SystemExit("Выберите backend или llm.")
    # Не переносим DLL в окружение API. Обработчик загружает GGUF в отдельном процессе.
    configured = env.get("AI_LLM_PYTHON") or dotenv_values(BACKEND / ".env").get("AI_LLM_PYTHON")
    python = configured or sys.executable
    if not Path(python).is_absolute() or not Path(python).is_file():
        raise SystemExit("Проверьте абсолютный путь AI_LLM_PYTHON в backend/.env.")
    env["AI_LLM_MODE"] = "embedded"
    return [python, "-m", "app.inference.worker"], env


if __name__ == "__main__":
    args, env = command(sys.argv[1] if len(sys.argv) == 2 else "")
    try:
        if sys.argv[1] == "llm":
            print("Модель · 127.0.0.1:8001. Нужен Python с llama_cpp. Путь задаётся в AI_LLM_PYTHON.", flush=True)
        sys.exit(subprocess.run(args, cwd=BACKEND, env=env).returncode)
    except KeyboardInterrupt:
        sys.exit(0)
    except OSError:
        sys.exit("Не удалось запустить процесс. Проверьте путь к Python и права на запуск.")
