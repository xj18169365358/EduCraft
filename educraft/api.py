from collections import deque
from datetime import UTC, datetime
from threading import Lock
from time import monotonic, time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, HttpUrl, SecretStr, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import add_session, cookie_name, encode_password, token_digest, verify_password
from .models import Account, LoginSession, ModelReviewer, ModelSettings, Source
from .providers import Provider, ProviderError, check_connection


router = APIRouter(prefix="/api")
SourceKind = Literal["curriculum", "policy", "textbook", "research", "case", "other"]


def session(request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db


DB = Annotated[Session, Depends(session)]


def active_login(request: Request, db: Session) -> LoginSession | None:
    token = request.cookies.get(cookie_name(request))
    if not token or len(token) > 128:
        return None
    login = db.get(LoginSession, token_digest(token))
    if login and login.expires_at > time():
        account = db.get(Account, login.account_id)
        if account and account.enabled:
            return login
    return None


def account_id(request: Request, db: DB) -> int:
    login = active_login(request, db)
    if not login:
        raise HTTPException(401, "请先登录工作台。")
    return login.account_id


Owner = Annotated[int, Depends(account_id)]
Role = Literal["admin", "reviewer", "teacher"]
LoginName = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[a-z0-9][a-z0-9_-]{1,39}$")]


def reviewer_id(owner: Owner, db: DB) -> int:
    if db.get(Account, owner).role not in ("admin", "reviewer"):
        raise HTTPException(403, "此操作需要工作区管理员或审核员权限。")
    return owner


def admin_id(owner: Owner, db: DB) -> int:
    if db.get(Account, owner).role != "admin":
        raise HTTPException(403, "此操作需要工作区管理员权限。")
    return owner


Reviewer = Annotated[int, Depends(reviewer_id)]
Admin = Annotated[int, Depends(admin_id)]


class PasswordInput(BaseModel):
    password: SecretStr = Field(min_length=8, max_length=128)


class SetupInput(PasswordInput):
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class LoginInput(PasswordInput):
    login_name: LoginName = "owner"


class AccountState(BaseModel):
    initialized: bool
    display_name: str | None = None
    role: Role | None = None
    login_name: str | None = None


def account_state(user: Account) -> AccountState:
    return AccountState(initialized=True, display_name=user.display_name, role=user.role, login_name=user.login_name)


class LoginAttempts:
    def __init__(self):
        self._attempts: deque[float] = deque()
        self._lock = Lock()

    def attempt(self):
        now = monotonic()
        with self._lock:
            while self._attempts and now - self._attempts[0] >= 60:
                self._attempts.popleft()
            if len(self._attempts) >= 8:
                raise HTTPException(429, "登录尝试过多，请稍等一分钟。")
            self._attempts.append(now)

    def reset(self):
        with self._lock:
            self._attempts.clear()


@router.get("/account", response_model=AccountState)
def account(request: Request, db: DB):
    if login := active_login(request, db):
        return account_state(db.get(Account, login.account_id))
    return AccountState(initialized=db.get(Account, 1) is not None)


@router.post("/account/setup", response_model=AccountState, status_code=201)
def setup(data: SetupInput, request: Request, response: Response, db: DB):
    if db.get(Account, 1):
        raise HTTPException(409, "本地账号已创建，请登录。")
    user = Account(id=1, display_name=data.display_name, password_hash=encode_password(data.password.get_secret_value()),
                   login_name="owner", role="admin", enabled=True)
    db.add(user)
    try:
        db.flush()
        add_session(db, request, response, user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "本地账号已创建，请登录。") from None
    return account_state(user)


@router.post("/account/login", response_model=AccountState)
def login(data: LoginInput, request: Request, response: Response, db: DB):
    request.app.state.login_attempts.attempt()
    user = db.scalar(select(Account).where(Account.login_name == data.login_name))
    # A missing handle performs the same password derivation as an existing handle.
    stored = user.password_hash if user else "9e950e558983b20535d28fa7b913423c:" + "0" * 64
    matches = verify_password(data.password.get_secret_value(), stored)
    if not user or not user.enabled or not matches:
        raise HTTPException(401, "账号或密码不正确。")
    add_session(db, request, response, user.id)
    db.commit()
    request.app.state.login_attempts.reset()
    return account_state(user)


@router.post("/account/logout", status_code=204)
def logout(request: Request, response: Response, db: DB):
    if login := active_login(request, db):
        db.delete(login)
        db.commit()
    response.delete_cookie(cookie_name(request), secure=request.url.scheme == "https", httponly=True, samesite="strict")


class SourceInput(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    organization: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    kind: SourceKind
    url: HttpUrl
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""

    @field_validator("url")
    @classmethod
    def public_link(cls, url: HttpUrl) -> HttpUrl:
        if url.username is not None or url.password is not None:
            raise ValueError("来源网址不能包含账号或密码。")
        return url


class SourceView(SourceInput):
    id: UUID
    created_at: datetime
    review_status: str


@router.get("/sources", response_model=list[SourceView])
def sources(owner: Owner, db: DB):
    return db.scalars(select(Source).where(Source.account_id == owner).order_by(Source.created_at.desc(), Source.id)).all()


@router.get("/sources/{source_id}", response_model=SourceView)
def get_source(source_id: UUID, owner: Owner, db: DB):
    record = db.get(Source, str(source_id))
    if not record or record.account_id != owner:
        raise HTTPException(404, "找不到这条来源。")
    return record


@router.put("/sources/{source_id}", response_model=SourceView, status_code=201)
def create_source(source_id: UUID, data: SourceInput, owner: Owner, db: DB, response: Response):
    values = data.model_dump(mode="json")
    statement = insert(Source).values(
        id=str(source_id), account_id=owner, **values,
        created_at=datetime.now(UTC).isoformat(), review_status="pending",
    ).on_conflict_do_nothing(index_elements=[Source.id])
    inserted = db.execute(statement).rowcount == 1
    record = db.get(Source, str(source_id))
    if not inserted:
        if record.account_id != owner or any(getattr(record, key) != value for key, value in values.items()):
            raise HTTPException(409, "这条记录已经保存。请返回列表查看，或重新新建一条。")
        response.status_code = 200
    db.commit()
    return record


class SettingsInput(BaseModel):
    provider: Provider = "disabled"
    model: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""

    @field_validator("model")
    @classmethod
    def reject_control_characters(cls, model: str) -> str:
        if any(not ch.isprintable() for ch in model):
            raise ValueError("请输入有效的模型名称。")
        return model


class ConnectionInput(SettingsInput):
    key: SecretStr = Field(default=SecretStr(""), max_length=512)


@router.get("/model-settings", response_model=SettingsInput)
def settings(owner: Owner, db: DB):
    return db.get(ModelSettings, owner) or SettingsInput()


@router.put("/model-settings", response_model=SettingsInput)
def save_settings(data: SettingsInput, owner: Owner, db: DB):
    values = data.model_dump()
    if data.provider == "disabled":
        values["model"] = ""
    statement = insert(ModelSettings).values(account_id=owner, **values)
    db.execute(statement.on_conflict_do_update(index_elements=[ModelSettings.account_id], set_=values))
    db.commit()
    return values


@router.post("/model-settings/check")
def probe(data: ConnectionInput, owner: Owner, db: DB):
    from .credentials import key_for

    try:
        check_connection(data.provider, data.model, key_for(db, owner, data.provider, data.key.get_secret_value().strip()))
    except ProviderError as error:
        raise HTTPException(400, str(error)) from None
    return {"message": "已连接服务商，模型列表包含所填名称。"}


@router.get("/model-settings/reviewer", response_model=SettingsInput)
def reviewer_model(owner: Owner, db: DB):
    return db.get(ModelReviewer, owner) or SettingsInput()


@router.put("/model-settings/reviewer", response_model=SettingsInput)
def save_reviewer_model(data: SettingsInput, owner: Owner, db: DB):
    values = data.model_dump()
    if data.provider == "disabled":
        values["model"] = ""
    statement = insert(ModelReviewer).values(account_id=owner, **values)
    db.execute(statement.on_conflict_do_update(index_elements=[ModelReviewer.account_id], set_=values))
    db.commit()
    return values
