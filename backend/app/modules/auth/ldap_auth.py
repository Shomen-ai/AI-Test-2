"""Доменный вход по подтверждённому bind. До проверки TLS пароль не передаётся."""
import logging
import ssl

from app.core import config

log = logging.getLogger(__name__)


class DirectoryUnavailable(Exception):
    """Отказ соединения или конфигурации. Не раскрываем детали каталога клиенту."""


def enabled() -> bool:
    return bool(config.LDAP_URL)


def _account(username: str) -> str | None:
    """Привести разрешённые формы входа к короткому логину одного настроенного домена."""
    if "\\" in username:
        domain, _, short = username.partition("\\")
        if not config.LDAP_NETBIOS or domain.lower() != config.LDAP_NETBIOS.lower():
            return None
    elif "@" in username:
        short, _, domain = username.partition("@")
        if not config.LDAP_DOMAIN or domain.lower() != config.LDAP_DOMAIN.lower():
            return None
    else:
        short = username
    if not short or "\\" in short or "@" in short:
        return None
    return short


def _bind_name(username: str) -> str:
    return f"{username}@{config.LDAP_DOMAIN}" if config.LDAP_DOMAIN else username


def authenticate(username: str, password: str) -> dict | None:
    """Подтвердить учётную запись в AD. Пустой пароль способен дать анонимный bind."""
    short = _account(username)
    if not short or not password:
        return None
    try:
        from ldap3 import NONE, Connection, Server, Tls
        from ldap3.core.exceptions import LDAPException
        from ldap3.utils.conv import escape_filter_chars
    except ImportError:
        log.error("Установите ldap3 и pyasn1 из комплекта приложения.")
        raise DirectoryUnavailable from None

    conn = None
    try:
        tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=config.LDAP_CA_FILE or None)
        server = Server(config.LDAP_URL, tls=tls, get_info=NONE, connect_timeout=config.LDAP_TIMEOUT)
        conn = Connection(server, user=_bind_name(short), password=password,
                          auto_bind=False, auto_referrals=False, receive_timeout=config.LDAP_TIMEOUT)
        if not server.ssl and not conn.start_tls(read_server_info=False):
            raise DirectoryUnavailable
        if not conn.bind():
            return None

        # Данные профиля необязательны, ключом БД остаётся проверенный логин.
        person = {"username": short, "display_name": "", "email": ""}
        if config.LDAP_BASE_DN:
            try:
                conn.search(
                    search_base=config.LDAP_BASE_DN,
                    search_filter=f"({config.LDAP_USER_ATTR}={escape_filter_chars(short)})",
                    attributes=["displayName", "mail"],
                    size_limit=1,
                )
                if conn.entries:
                    entry = conn.entries[0]
                    person["display_name"] = str(getattr(entry, "displayName", "") or "")
                    person["email"] = str(getattr(entry, "mail", "") or "")
            except (LDAPException, OSError):
                log.warning("LDAP не вернул дополнительные атрибуты.")
        return person
    except (LDAPException, OSError, ValueError, DirectoryUnavailable) as exc:
        # Не журналируем сообщения библиотеки, логин, сетевые адреса или секреты.
        log.warning("Ошибка соединения с каталогом (%s)", type(exc).__name__)
        raise DirectoryUnavailable from None
    finally:
        if conn is not None:
            try:
                conn.unbind()
            except (LDAPException, OSError):
                log.warning("Не удалось штатно закрыть соединение с LDAP.")
