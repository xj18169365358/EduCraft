"""Administrator-managed local workspace accounts."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from .api import Admin, DB, LoginName, SetupInput
from .auth import encode_password
from .models import Account, LoginSession


router = APIRouter(prefix="/api/members")


class NewMember(SetupInput):
    login_name: LoginName
    role: Literal["teacher", "reviewer"] = "teacher"


class SetEnabled(BaseModel):
    enabled: bool


def member_record(user: Account) -> dict:
    return {"id": user.id, "login_name": user.login_name, "display_name": user.display_name,
            "role": user.role, "enabled": user.enabled}


@router.get("")
def members(_owner: Admin, db: DB):
    return [member_record(user) for user in db.scalars(select(Account).order_by(Account.id))]


@router.post("", status_code=201)
def add_member(data: NewMember, _owner: Admin, db: DB):
    user = Account(login_name=data.login_name, display_name=data.display_name, role=data.role, enabled=True,
                   password_hash=encode_password(data.password.get_secret_value()))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "此账号名称已存在。") from None
    return member_record(user)


@router.put("/{member_id}")
def update_enabled(member_id: int, data: SetEnabled, _owner: Admin, db: DB):
    user = db.get(Account, member_id)
    if not user:
        raise HTTPException(404, "找不到成员。")
    if user.role == "admin":
        raise HTTPException(422, "工作区的主账号需要保持可用。")
    user.enabled = data.enabled
    if not data.enabled:
        db.execute(delete(LoginSession).where(LoginSession.account_id == user.id))
    db.commit()
    return member_record(user)
