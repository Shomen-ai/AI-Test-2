"""Проверки локальных компонентов без генерации, чтения документов и изменения настроек."""
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

from app.core import config
from app.inference import runtime
from app.modules.ocr import recognize

GIB = 1024 ** 3


def run_probe(*args):
    """Только фиксированные вызовы из этого модуля. Вывод и ошибки в ответ не попадают."""
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, timeout=3, check=True).stdout


def memory():
    if sys.platform == "win32":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                        ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                        ("other", ctypes.c_uint64 * 5)]

        state = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
            raise OSError
        return "ok", f"Доступно {state.available/GIB:.1f} из {state.total/GIB:.1f} ГиБ."
    pages = os.sysconf("SC_PHYS_PAGES")
    page_size = os.sysconf("SC_PAGE_SIZE")
    if pages <= 0 or page_size <= 0:
        raise OSError
    return "ok", f"Всего {pages * page_size/GIB:.1f} ГиБ."


def disk():
    usage = shutil.disk_usage(config.ROOT)
    return "ok", f"Свободно {usage.free/GIB:.1f} из {usage.total/GIB:.1f} ГиБ."


def gpu():
    binary = shutil.which("nvidia-smi.exe" if os.name == "nt" else "nvidia-smi")
    if not binary or not Path(binary).is_absolute():
        return "unknown", "Утилита nvidia-smi не найдена."
    root = ElementTree.fromstring(run_probe(binary, "-q", "-x"))
    cards = root.findall("gpu")
    if not cards:
        return "unknown", "Драйвер не сообщил о доступных видеокартах."
    details = [f"{card.findtext('product_name', 'NVIDIA')} ({card.findtext('fb_memory_usage/total', '—')})"
               for card in cards]
    cuda = root.findtext("cuda_version")
    summary = ", ".join(details) + f". Драйвер {root.findtext('driver_version', '—')}."
    if not cuda or cuda == "N/A":
        return "unknown", summary + " Нет сведений о поддержке CUDA."
    return "ok", summary + f" Драйвер поддерживает CUDA до версии {cuda}."


def llama():
    if config.AI_LLM_MODE == "worker":
        if runtime.worker_available():
            return "ok", "Процесс модели на 127.0.0.1:8001 доступен. Генерация не запускалась."
        return "error", "Нет связи с моделью. Проверьте запуск scripts/run_llm.cmd."
    # Изолируем импорт нативной библиотеки. Конструктор Llama не вызывается.
    run_probe(sys.executable, "-I", "-B", "-c", "from llama_cpp import Llama")
    return "ok", "Импорт llama_cpp выполнен. Генерация и ускорение не проверялись."


def ocr():
    data = recognize.TESSDATA
    if data.is_dir():
        missing = [lang for lang in ("rus", "eng") if not (data / f"{lang}.traineddata").is_file()]
        if missing:
            return "error", "Отсутствуют языковые данные " + ", ".join(missing) + "."
        run_probe(sys.executable, "-I", "-B", str(Path(__file__).with_name("languages.py")), str(data.resolve()))
        return "ok", "Tesserocr загрузил языки rus и eng."
    binary = recognize.executable()
    if not binary:
        return "error", "Нет каталога языковых данных и системного Tesseract."
    if not Path(binary).is_absolute() or Path(binary).name.lower() not in ("tesseract", "tesseract.exe"):
        return "unknown", "Настроен нестандартный исполняемый файл OCR. Запуск пропущен."
    languages = run_probe(binary, "--list-langs").splitlines()
    if not {b"rus", b"eng"}.issubset(languages):
        return "error", "В списке языков Tesseract нет полного набора rus и eng."
    return "ok", "В списке языков Tesseract есть rus и eng."


def report():
    checks = []

    def add(key, group, title, status, detail, hint=""):
        checks.append(dict(id=key, group=group, title=title, status=status, detail=detail, hint=hint))

    def probe(key, group, title, read, hint):
        try:
            status, detail = read()
        except subprocess.TimeoutExpired:
            status, detail = "unknown", "За 3 секунды ответ не получен."
        except subprocess.CalledProcessError:
            status, detail = "error", "Проверка компонента завершилась с ошибкой."
        except (OSError, ValueError, ElementTree.ParseError):
            status, detail = "unknown", "Не удалось получить сведения."
        add(key, group, title, status, detail, hint if status != "ok" else "")

    add("server", "Сервер", "Ядро приложения", "ok",
        f"API отвечает. Python {sys.version.split()[0]}, логических процессоров {os.cpu_count() or '—'}.")
    # admin_only уже прочитал пользователя и сессию из БД в этом запросе.
    driver = "SQLite" if config.DB_DRIVER == "sqlite" else "Oracle"
    add("database", "Сервер", "База данных", "ok",
        f"{driver}. При авторизации прочитаны таблицы пользователей и сессий.")
    probe("ram", "Сервер", "Оперативная память", memory, "Проверьте объём памяти средствами ОС.")
    probe("disk", "Сервер", "Диск приложения", disk, "Проверьте доступ к диску приложения.")
    probe("gpu", "Сервер", "NVIDIA и CUDA", gpu,
          "Если используете NVIDIA, проверьте драйвер и доступность nvidia-smi.")
    probe("llama_cpp", "Чат", "Движок llama.cpp", llama,
          "Проверьте установку совместимой сборки llama-cpp-python и её библиотек.")
    models = []
    try:
        models = runtime.list_models()
    except OSError:
        add("gguf", "Чат", "Модели GGUF", "error", "Не удалось прочитать каталог моделей.",
            "Проверьте доступ к каталогу MODELS_DIR.")
    else:
        if models:
            loaded = sum(model["loaded"] for model in models)
            small = any(model["size_mb"] == 0 for model in models)
            add("gguf", "Чат", "Модели GGUF", "warning" if small else "ok",
                f"Найдено файлов {len(models)}, загружено {loaded}.",
                "Проверьте целостность файлов с размером 0 МБ." if small else "")
        else:
            add("gguf", "Чат", "Модели GGUF", "warning", "Файлов GGUF не найдено.",
                "Поместите модель в каталог MODELS_DIR.")
    probe("ocr", "Распознавание", "Tesseract", ocr,
          "Проверьте tesserocr и файлы rus.traineddata и eng.traineddata либо системный Tesseract.")
    # Эти библиотеки импортируются модулем распознавания при запуске API.
    for key, title, modules in (("pdf", "PDF", ("pypdfium2", "PIL.Image")),
                                ("docx", "DOCX", ("docx", "lxml.etree"))):
        ready = all(sys.modules.get(name) is not None for name in modules)
        add(key, "Распознавание", title, "ok" if ready else "error",
            "Загружены библиотеки " + ", ".join(modules) + "." if ready else "Библиотеки не загружены.",
            "" if ready else "Проверьте установку зависимостей из requirements.txt.")
    return {"checked_at": datetime.now(timezone.utc).isoformat(), "checks": checks, "models": models}
