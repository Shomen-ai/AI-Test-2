"""Общие значения по умолчанию и частные переопределения в строке сессии."""
import json
import oracledb
from fastapi import HTTPException
from app.core import config
from typing import Any

from app.core import db


class Setting:
    def __init__(self, default: Any, cast, cold: bool, title: str):
        self.default = default
        self.cast = cast
        self.cold = cold
        self.title = title


def _to_bool(v: str) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


# Базовые параметры. Признак cold означает, что при изменении модель загружается заново.
SPEC: dict[str, Setting] = {
    "model_name": Setting("", str, True, "Модель"),
    "n_ctx": Setting(8192, int, True, "Размер контекста, токенов"),
    "n_gpu_layers": Setting(-1, int, True, "Слоёв на GPU (-1 — все)"),
    "temperature": Setting(0.7, float, False, "Температура"),
    "max_tokens": Setting(1024, int, False, "Потолок длины ответа, токенов"),
    "system_prompt": Setting("", str, False, "Системный промпт"),
    "thinking_enabled": Setting(True, _to_bool, False, "Размышления по умолчанию"),
    # список через запятую: у Qwen3 /no_think документирован, у прочих
    # моделей поведение не проверено, поэтому включается вручную
    "thinking_models": Setting("", str, False, "Модели с поддержкой размышлений"),
}


def defaults():
    """Старые dpis_settings используются только для чтения базовых значений."""
    values = {key: spec.default for key, spec in SPEC.items()}
    for row in db.query_all("SELECT skey, sval FROM dpis_settings"):
        key, value = row["skey"], row["sval"]
        if key in SPEC and value is not None:
            try:
                values[key] = SPEC[key].cast(value)
            except (TypeError, ValueError):
                continue
    return values


def _session(cur, user, lock=False):
    # Токен проверяем повторно в той же транзакции, чтобы выход не воскресил настройки.
    suffix = " FOR UPDATE" if lock and config.DB_DRIVER == "oracle" else ""
    cur.execute("SELECT settings_json FROM dpis_sessions WHERE token=:token AND user_id=:uid "
                "AND expires_at > " + db.now_sql() + suffix,
                {"token":user["token"], "uid":user["id"]})
    row = cur.fetchone()
    if not row:
        raise HTTPException(401, "Сессия истекла")
    return json.loads(row[0] or "{}")


def for_session(user):
    base = defaults()
    if user["is_admin"]:
        with db.get_conn() as conn:
            base.update(_session(conn.cursor(), user))
    return base


def save(user, changes):
    """Блокируем запись на время объединения частичного запроса с прежними значениями."""
    base = defaults()
    with db.get_conn() as conn:
        cur = conn.cursor()
        if config.DB_DRIVER == "sqlite":
            cur.execute("BEGIN IMMEDIATE")
        state = _session(cur, user, lock=True)
        state.update(changes)
        values = {**base, **state}
        if values["max_tokens"] + 64 >= values["n_ctx"]:
            raise HTTPException(422, "Уменьшите длину ответа или увеличьте размер контекста")
        if config.DB_DRIVER == "oracle":
            cur.setinputsizes(payload=oracledb.DB_TYPE_CLOB)
        cur.execute("UPDATE dpis_sessions SET settings_json=:payload WHERE token=:token AND user_id=:uid",
                    {"payload":json.dumps(state, ensure_ascii=False), "token":user["token"], "uid":user["id"]})
        conn.commit()
