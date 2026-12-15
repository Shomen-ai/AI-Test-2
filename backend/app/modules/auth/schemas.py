"""Схемы авторизации."""
from pydantic import BaseModel, Field


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-zА-Яа-я0-9_.-]+$")
    password: str = Field(min_length=6, max_length=128)


class LoginCredentials(Credentials):
    """Допустимы короткий логин, пользователь@домен и NETBIOS\\пользователь."""
    username: str = Field(
        min_length=3, max_length=320,
        pattern=r"^(?:[A-Za-zА-Яа-я0-9_.-]{1,64}\\)?[A-Za-zА-Яа-я0-9_.-]{1,64}(?:@[A-Za-z0-9.-]{1,255})?$",
    )


class AuthOut(BaseModel):
    token: str
    username: str


class AuthMode(BaseModel):
    ldap: bool


class UserOut(BaseModel):
    id: int
    is_admin: bool
    settings_scope: str = "session"
    username: str


class OkOut(BaseModel):
    ok: bool
