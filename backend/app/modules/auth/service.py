"""Пароли, сессионные токены и учётные записи.

Два режима входа, переключаются одним LDAP_URL в .env:

* локальный (по умолчанию) — PBKDF2 из stdlib, пароли в DPIS_USERS;
* доменный — проверка bind'ом в Active Directory, пароль в БД не попадает,
  учётка заводится автоматически при первом входе.

Механика сессий в обоих режимах одна: opaque-токен в DPIS_SESSIONS.
Функции этого модуля ничего не знают про HTTP — статусы ответов
расставляет роутер.
"""
import hashlib
import secrets

import oracledb
import sqlite3

from app.core import config, db
from . import ldap_auth

_PBKDF2_ITERATIONS = 200_000


class UserExists(Exception):
    """Логин занят — при локальной регистрации."""


def ldap_enabled() -> bool:
    return ldap_auth.enabled()


def hash_password(password: str, salt_hex: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), _PBKDF2_ITERATIONS
    ).hex()


def issue_token(user_id: int) -> str:
    token = secrets.token_urlsafe(48)
    expiry = ("datetime('now', '+' || :ttl_hours || ' hours')" if config.DB_DRIVER == "sqlite"
              else "SYSDATE + :ttl_hours / 24")
    db.execute(
        f"""
        INSERT INTO dpis_sessions (token, user_id, expires_at)
        VALUES (:token, :user_id, {expiry})
        """,
        {"token": token, "user_id": user_id, "ttl_hours": config.TOKEN_TTL_HOURS},
    )
    return token


def _existing_domain_id(username: str) -> int | None:
    # Старые записи AD могли быть созданы с разным регистром. Не присоединяем
    # локальные аккаунты и не выбираем произвольно из нескольких совпадений.
    # LOWER в SQLite работает только для ASCII. Для русских логинов фильтруем
    # строки той же длины и сравниваем регистр в Python.
    unicode_sqlite = config.DB_DRIVER == "sqlite" and not username.isascii()
    condition = "LENGTH(username) = LENGTH(:u)" if unicode_sqlite else "LOWER(username) = LOWER(:u)"
    rows = db.query_all(
        f"""SELECT id, username, CASE WHEN password_hash IS NULL AND salt IS NULL
                                  THEN 1 ELSE 0 END AS is_domain
            FROM dpis_users WHERE {condition}""",
        {"u": username},
    )
    if unicode_sqlite:
        rows = [row for row in rows if row["username"].lower() == username]
    if not rows:
        return None
    if len(rows) != 1 or not rows[0]["is_domain"]:
        raise UserExists(username)
    return int(rows[0]["id"])


def user_id_for(username: str) -> int:
    """Создать запись после успешной проверки AD. Уникальность обеспечивает БД."""
    username = username.lower()
    existing = _existing_domain_id(username)
    if existing is not None:
        return existing
    try:
        return db.insert_returning_id(
            """
            INSERT INTO dpis_users (id, username)
            VALUES (dpis_users_seq.NEXTVAL, :username)
            RETURNING id INTO :out_id
            """,
            {"username": username},
        )
    except (oracledb.IntegrityError, sqlite3.IntegrityError):
        # Два первых входа могли прийти параллельно.
        existing = _existing_domain_id(username)
        if existing is None:
            raise
        return existing


def username_for(user_id: int) -> str:
    """Для UPN и NETBIOS возвращаем то же имя, что и /auth/me."""
    return db.query_one("SELECT username FROM dpis_users WHERE id = :id", {"id": user_id})["username"]


def register_local(username: str, password: str) -> int:
    """Заводит локальную учётку. UserExists — если логин занят."""
    salt = secrets.token_hex(16)
    try:
        return db.insert_returning_id(
            """
            INSERT INTO dpis_users (id, username, password_hash, salt)
            VALUES (dpis_users_seq.NEXTVAL, :username, :password_hash, :salt)
            RETURNING id INTO :out_id
            """,
            {
                "username": username,
                "password_hash": hash_password(password, salt),
                "salt": salt,
            },
        )
    except (oracledb.IntegrityError, sqlite3.IntegrityError) as e:
        raise UserExists(username) from e


def authenticate(username: str, password: str) -> int | None:
    """Проверяет пару логин/пароль тем способом, который включён. None — отказ."""
    if ldap_auth.enabled():
        person = ldap_auth.authenticate(username, password)
        return user_id_for(person["username"]) if person else None

    row = db.query_one(
        "SELECT id, password_hash, salt FROM dpis_users WHERE username = :u",
        {"u": username},
    )
    # password_hash пуст у доменных учёток — локальным паролем такие не пускаем
    if row is None or not row["password_hash"] or not row["salt"]:
        return None
    if not secrets.compare_digest(row["password_hash"], hash_password(password, row["salt"])):
        return None
    return int(row["id"])


def resolve_token(token: str) -> dict | None:
    """Живая сессия -> {'id', 'username'}; истёкшая или чужая -> None."""
    # После переключения источника входа токены старого режима не дают доступа.
    marker = "IS NULL" if ldap_enabled() else "IS NOT NULL"
    row = db.query_one(
        f"""
        SELECT u.id, u.username
        FROM dpis_sessions s JOIN dpis_users u ON u.id = s.user_id
        WHERE s.token = :token AND s.expires_at > {db.now_sql()}
          AND u.password_hash {marker} AND u.salt {marker}
        """,
        {"token": token},
    )
    if row is None:
        return None
    return {"id": int(row["id"]), "username": row["username"]}


def revoke_token(token: str) -> None:
    db.execute("DELETE FROM dpis_sessions WHERE token = :token", {"token": token})
