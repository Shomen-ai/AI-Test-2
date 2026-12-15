"""Маршруты авторизации: регистрация, вход, выход."""
from fastapi import APIRouter, Depends, HTTPException

from app.deps import current_user
from app.modules.auth.schemas import AuthMode, AuthOut, Credentials, LoginCredentials, OkOut, UserOut
from . import ldap_auth, service as auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/mode", response_model=AuthMode)
def mode():
    """Публичная ручка для фронта: показывать ли вкладку регистрации."""
    return AuthMode(ldap=auth_service.ldap_enabled())


@router.post("/register", response_model=AuthOut)
def register(body: Credentials):
    if auth_service.ldap_enabled():
        raise HTTPException(
            status_code=403,
            detail="Регистрация отключена: учётные записи берутся из домена",
        )
    try:
        user_id = auth_service.register_local(body.username, body.password)
    except auth_service.UserExists:
        raise HTTPException(status_code=409, detail="Такой пользователь уже есть")
    return AuthOut(token=auth_service.issue_token(user_id), username=body.username)


@router.post("/login", response_model=AuthOut)
def login(body: LoginCredentials):
    try:
        user_id = auth_service.authenticate(body.username, body.password)
    except ldap_auth.DirectoryUnavailable:
        raise HTTPException(503, "Доменный вход недоступен. Обратитесь к администратору.") from None
    except auth_service.UserExists:
        raise HTTPException(409, "Конфликт имён учётных записей. Обратитесь к администратору.") from None
    if user_id is None:
        raise HTTPException(status_code=401, detail="Неверный логин или пароль")
    username = auth_service.username_for(user_id) if auth_service.ldap_enabled() else body.username
    return AuthOut(token=auth_service.issue_token(user_id), username=username)


@router.get("/me", response_model=UserOut)
def me(user: dict = Depends(current_user)):
    return UserOut(id=user["id"], username=user["username"], is_admin=user["is_admin"])


@router.post("/logout", response_model=OkOut)
def logout(user: dict = Depends(current_user)):
    auth_service.revoke_token(user["token"])
    return OkOut(ok=True)
