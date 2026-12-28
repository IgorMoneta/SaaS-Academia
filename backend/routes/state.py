import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from services import app_database
from services.security import current_account


router = APIRouter()

MAX_STATE_BYTES = 2 * 1024 * 1024


class AppState(BaseModel):
    profile: dict[str, Any] = {}
    workout_plans: list[dict[str, Any]] = []
    exercises: list[dict[str, Any]] = []
    load_logs: list[dict[str, Any]] = []
    measurements: list[dict[str, Any]] = []


class SaveStateInput(BaseModel):
    state: AppState
    revision: int


def checked_state(state: AppState) -> dict[str, Any]:
    data = state.model_dump()
    if len(json.dumps(data, ensure_ascii=False).encode()) > MAX_STATE_BYTES:
        raise HTTPException(413, "Limite de dados da conta excedido.")
    return data


@router.get("/state")
def get_state(account: dict = Depends(current_account)):
    return {"user": account, **app_database.load_state(account["id"])}


@router.put("/state")
def put_state(body: SaveStateInput, account: dict = Depends(current_account)):
    try:
        revision = app_database.save_state(
            account["id"], checked_state(body.state), body.revision
        )
    except app_database.RevisionConflict:
        raise HTTPException(409, "Os dados foram alterados em outro dispositivo.")
    return {"revision": revision}
