"""Подготовить .venv, wheelhouse и интерфейс или установить готовый комплект без сети."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
WHEELS = ROOT / "wheelhouse"
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="установка из локальных пакетов и готового интерфейса")
    parser.add_argument("--llm", action="store_true", help="установить локальный wheel llama-cpp-python")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 11) or sys.maxsize <= 2**32 or sys.implementation.name != "cpython":
        parser.error("Нужен 64-битный CPython 3.11. См. docs/setup.md.")
    if os.name == "nt" and sysconfig.get_platform() != "win-amd64":
        parser.error("Для Windows нужен Python 3.11 x64.")
    if VENV.is_symlink() or (VENV.exists() and not (VENV / "pyvenv.cfg").is_file()):
        parser.error("Проверьте .venv. Используйте отдельное локальное окружение проекта.")

    requirements = ["-r", "backend/requirements.txt"]
    if args.llm:
        wheels = list(WHEELS.glob("llama_cpp_python-*.whl"))
        if len(wheels) != 1:
            parser.error("Нужен ровно один wheelhouse/llama_cpp_python-*.whl под вашу платформу и requirements-llm.txt.")
        requirements.extend(["-r", "backend/requirements-llm.txt", str(wheels[0])])
    build_offline = args.offline and not (FRONTEND / "dist/index.html").is_file()
    if args.offline:
        if build_offline:
            npm = shutil.which("npm.cmd")
            if os.name != "nt" or not npm or not shutil.which("node") or not (FRONTEND / "offline/win-x64").is_dir():
                parser.error("Перенесите frontend/dist или установите Node.js x64 и комплект frontend/offline/win-x64.")
        if not any(WHEELS.glob("*.whl")):
            parser.error("Перенесите wheelhouse с пакетами для этой ОС и версии Python.")
    else:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm or not shutil.which("node"):
            parser.error("Нужны Node.js и npm в PATH для сборки. См. docs/setup.md.")

    if VENV.exists():
        # У перенесённой с другого ПК .venv может отсутствовать базовый python.exe.
        if not PYTHON.is_file() or subprocess.run([PYTHON, "-I", "-V"], capture_output=True).returncode:
            backup = ROOT / (".venv.previous-" + uuid4().hex[:8])
            VENV.rename(backup)
            print("Сохранено нерабочее окружение:", backup.name)
    if not VENV.exists():
        subprocess.run([sys.executable, "-I", "-m", "venv", VENV], check=True)
    interpreter = subprocess.check_output(
        [PYTHON, "-I", "-c", "import sys, sysconfig; print(sys.implementation.cache_tag, sysconfig.get_platform())"],
        text=True,
    )
    if interpreter.split() != [sys.implementation.cache_tag, sysconfig.get_platform()]:
        parser.error("В .venv другая версия Python или платформа. Подготовьте чистую копию проекта.")
    pip = [PYTHON, "-I", "-m", "pip", "--disable-pip-version-check", "--require-virtualenv"]
    packages = ["--only-binary=:all:", *requirements]
    if not args.offline:
        subprocess.run([*pip, "--cache-dir", ".pip-cache", "download", "-d", "wheelhouse", *packages],
                       cwd=ROOT, check=True)

    # Установка всегда из локальных файлов. Игнорируем пользовательские настройки pip.
    local = [*pip, "--isolated", "--no-cache-dir"]
    env = {**os.environ, "PIP_CONFIG_FILE": os.devnull}
    links = ["--find-links=wheelhouse"]
    if (ROOT / "backend/offline").is_dir():
        links.append("--find-links=backend/offline")
    subprocess.run([*local, "install", "--no-index", *links, *packages],
                   cwd=ROOT, env=env, check=True)
    subprocess.run([*local, "check"], cwd=ROOT, env=env, check=True)
    if args.llm:
        subprocess.run([PYTHON, "-I", "-c", "from llama_cpp import Llama"], check=True)

    if not args.offline:
        command = [npm, "--cache=../.npm-cache", "--global=false", "--no-audit", "--no-fund"]
        subprocess.run([*command, "ci", "--include=dev", "--ignore-scripts"], cwd=FRONTEND, check=True)
        subprocess.run([*command, "run", "build"], cwd=FRONTEND, check=True)
    elif build_offline:
        subprocess.run([npm, "--offline", "--no-audit", "--no-fund", "run", "build"], cwd=FRONTEND, check=True)
    print("Готово. Запуск и проверка OCR и моделей описаны в docs/setup.md.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Установка прервана. {error}\nПроверьте .venv, платформу и комплект пакетов по docs/setup.md.")
