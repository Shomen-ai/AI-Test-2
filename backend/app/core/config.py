"""Конфигурация backend'а: всё через переменные окружения / .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

# Пустой список никому не даёт прав. Опечатка останавливает запуск.
def admin_ids(raw: str) -> frozenset[int]:
    parts = [piece.strip() for piece in raw.split(",") if piece.strip()]
    if any(not entry.isascii() or not entry.isdecimal() or int(entry) <= 0 for entry in parts):
        raise ValueError("ADMIN_USER_IDS должен содержать положительные ID через запятую")
    return frozenset(map(int, parts))


ADMIN_IDS = admin_ids(os.getenv("ADMIN_USER_IDS", ""))
DB_DRIVER = os.getenv("DB_DRIVER", "sqlite").lower()
if DB_DRIVER not in ("sqlite", "oracle"):
    raise ValueError("DB_DRIVER: sqlite или oracle")
SQLITE_PATH = Path(os.getenv("SQLITE_PATH", ROOT / "data" / "local.sqlite"))
MODELS_DIR = Path(os.getenv("MODELS_DIR", ROOT / "data" / "models"))
AI_LLM_MODE = os.getenv("AI_LLM_MODE", "embedded").lower()
if AI_LLM_MODE not in ("embedded", "worker"):
    raise ValueError("AI_LLM_MODE должен быть embedded или worker")
TESSDATA = Path(os.getenv("OCR_TESSDATA", ROOT / "data" / "tessdata"))


# Oracle 11g: обязателен thick-режим (Instant Client 19.x)
ORACLE_USER = os.getenv("ORACLE_USER", "APP_USER")
ORACLE_PASSWORD = os.getenv("ORACLE_PASSWORD", "")
ORACLE_DSN = os.getenv("ORACLE_DSN", "127.0.0.1:1521/ORCL")
# путь к распакованному Instant Client; пусто = клиент уже в PATH
ORACLE_CLIENT_DIR = os.getenv("ORACLE_CLIENT_DIR", "")

# Active Directory. Пусто = вход по локальному паролю из таблицы USERS,
# заполнено = проверка bind'ом в каталог, пароли в БД не хранятся.
LDAP_URL = os.getenv("LDAP_URL", "")  # ldap://dc.example.local:389 (или ldaps://...:636)
LDAP_DOMAIN = os.getenv("LDAP_DOMAIN", "")  # example.local — логин уходит как user@domain
LDAP_BASE_DN = os.getenv("LDAP_BASE_DN", "")  # пусто = не искать атрибуты, только проверить пароль
LDAP_USER_ATTR = os.getenv("LDAP_USER_ATTR", "sAMAccountName")
LDAP_NETBIOS = os.getenv("LDAP_NETBIOS", "")
LDAP_CA_FILE = os.getenv("LDAP_CA_FILE", "")
LDAP_TIMEOUT = int(os.getenv("LDAP_TIMEOUT", "10"))

# Сессии
TOKEN_TTL_HOURS = int(os.getenv("TOKEN_TTL_HOURS", "72"))

# Сборка фронта (после npm run build) — если папка существует,
# backend отдаёт её как статику и фронт живёт на том же порту
FRONTEND_DIST = os.getenv(
    "FRONTEND_DIST",
    str(ROOT.parent / "frontend" / "dist"),
)

CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()
]


def service_key_hashes(raw: str) -> dict[str, str]:
    """Отдельный владелец заданий для каждого сервиса. В конфиге только отпечатки."""
    import re
    keys = {}
    for pair in raw.split(",") if raw else []:
        name, _, digest = pair.strip().partition(":")
        if (not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name)
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or name in keys or digest in keys.values()):
            raise ValueError("Проверьте SERVICE_KEY_HASHES. Нужны уникальные пары имя:sha256")
        keys[name] = digest
    return keys


SERVICE_KEY_HASHES = service_key_hashes(os.getenv("SERVICE_KEY_HASHES", ""))
JOBS_PATH = Path(os.environ["JOBS_PATH"]) if os.getenv("JOBS_PATH") else None
