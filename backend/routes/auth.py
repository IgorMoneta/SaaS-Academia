import re
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AfterValidator, BaseModel, Field

from routes.state import AppState, checked_state
from services import app_database, security


router = APIRouter(prefix="/auth")


def _normalize_email(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("email invalido")
    return value


Email = Annotated[str, Field(max_length=254), AfterValidator(_normalize_email)]


class LoginInput(BaseModel):
    email: Email
    senha: str = Field(max_length=128)


class RegisterInput(BaseModel):
    email: Email
    senha: str = Field(min_length=8, max_length=128)
    state: AppState


def _session_response(account_id: str, email: str) -> dict:
    return {
        "token": security.start_session(account_id),
        "user": {"id": account_id, "email": email},
        **app_database.load_state(account_id),
    }


@router.post("/register", status_code=201)
def register(body: RegisterInput):
    security.register_limiter.hit("global")
    state = checked_state(body.state)
    account_id = f"user_{uuid4().hex}"
    try:
        app_database.create_account(
            account_id, body.email, security.hash_password(body.senha), state
        )
    except app_database.EmailAlreadyRegistered:
        raise HTTPException(409, "Este email ja esta cadastrado.")
    return _session_response(account_id, body.email)


@router.post("/login")
def login(body: LoginInput):
    security.login_limiter.hit(body.email)
    account = app_database.find_account_by_email(body.email)
    stored = account["password_hash"] if account else security.DUMMY_HASH
    if not security.verify_password(body.senha, stored) or account is None:
        raise HTTPException(401, "Email ou senha invalidos.")
    security.login_limiter.reset(body.email)
    return _session_response(account["id"], account["email"])


@router.post("/logout", status_code=204)
def logout(token: str = Depends(security.session_token)):
    security.end_session(token)
