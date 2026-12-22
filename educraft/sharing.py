"""Explicit, reviewed sharing copies inside the local workspace."""

from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .aid_models import WorkspaceShare, WorkspaceShareEvent
from .aids import AidId, aid_required, render_html, revision
from .api import DB, Owner, Reviewer
from .knowledge import now
from .models import Account


router = APIRouter(prefix="/api/community")
ALLOWED_AIDS = {"slides", "assignment", "activity", "rubric", "experiment", "resource"}


class Submission(BaseModel):
    aid_id: AidId
    version: Annotated[int, Field(ge=1)]
    category: Literal["resource", "case"]
    origin: Literal["classroom", "original", "ai_simulation"]
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    permission: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    confirmed: Literal[True]


class Decision(BaseModel):
    approve: bool
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


def share_view(item: WorkspaceShare, author: str):
    return {"id": item.id, "title": item.title, "category": item.category, "origin": item.origin, "purpose": item.purpose,
            "status": item.status, "author": author, "created_at": item.created_at, "version": item.aid_version}


def share_required(db: DB, owner: Owner, share_id: AidId):
    actor = db.get(Account, owner)
    item = db.get(WorkspaceShare, share_id)
    if not item or not (item.status == "published" or item.account_id == owner or actor.role in ("admin", "reviewer")):
        raise HTTPException(404, "找不到这份共享材料。")
    return actor, item


@router.get("")
def list_shares(owner: Owner, db: DB, category: Literal["", "resource", "case"] = "",
                view: Literal["published", "mine", "review"] = "published"):
    actor = db.get(Account, owner)
    if view == "review" and actor.role not in ("admin", "reviewer"):
        raise HTTPException(403, "审核队列仅审核员和管理员可查看。")
    status = {"published": WorkspaceShare.status == "published",
              "mine": WorkspaceShare.account_id == owner,
              "review": WorkspaceShare.status == "pending"}
    statement = select(WorkspaceShare, Account.display_name).join(Account, Account.id == WorkspaceShare.account_id)
    statement = statement.where(status[view])
    if category:
        statement = statement.where(WorkspaceShare.category == category)
    rows = db.execute(statement.order_by(WorkspaceShare.created_at.desc(), WorkspaceShare.id).limit(150))
    return [share_view(item, author) for item, author in rows]


@router.post("", status_code=201)
def submit(data: Submission, owner: Owner, db: DB):
    aid = aid_required(db, owner, data.aid_id)
    if aid.kind not in ALLOWED_AIDS or (data.category == "case" and aid.kind not in {"activity", "experiment"}):
        raise HTTPException(422, "此材料不能用所选类别共享。教学案例可从课堂活动或实验设计提交。")
    if aid.current_version != data.version:
        raise HTTPException(409, "请确认当前保存版本的共享内容。")
    saved = revision(db, aid, data.version)
    item = WorkspaceShare(id=uuid4().hex, aid_id=aid.id, aid_version=saved.number, account_id=owner,
                          category=data.category, title=saved.data["title"], purpose=data.purpose, origin=data.origin,
                          permission=data.permission, status="pending", created_at=now(), html=render_html(aid, saved, True))
    db.add(item)
    try:
        db.flush()
        db.add(WorkspaceShareEvent(share_id=item.id, actor_id=owner, action="pending", note="", created_at=item.created_at))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "这个版本已提交。可在「我的提交」查看状态，或保存新版本后重新提交。") from None
    return share_view(item, db.get(Account, owner).display_name)


@router.get("/{share_id}")
def share_detail(share_id: AidId, owner: Owner, db: DB):
    actor, item = share_required(db, owner, share_id)
    shared = share_view(item, db.get(Account, item.account_id).display_name)
    if actor.role in ("admin", "reviewer") or item.account_id == owner:
        history = db.execute(select(WorkspaceShareEvent, Account.display_name).join(Account, Account.id == WorkspaceShareEvent.actor_id)
                             .where(WorkspaceShareEvent.share_id == item.id).order_by(WorkspaceShareEvent.id))
        shared.update(permission=item.permission, own=item.account_id == owner,
                      events=[{"action": event.action, "note": event.note, "actor": name, "created_at": event.created_at}
                              for event, name in history])
    return shared


@router.get("/{share_id}/download")
def download_share(share_id: AidId, owner: Owner, db: DB):
    _actor, item = share_required(db, owner, share_id)
    return Response(item.html, media_type="text/html", headers={
        "Content-Disposition": 'attachment; filename="EduCraft-shared-material.html"',
    })


@router.post("/{share_id}/review")
def review_share(share_id: AidId, data: Decision, owner: Reviewer, db: DB):
    _actor, item = share_required(db, owner, share_id)
    if item.account_id == owner:
        raise HTTPException(403, "请由其他有权限的成员审核这份提交。")
    if item.status != "pending":
        raise HTTPException(409, "提交状态已更新。")
    change_status(db, item, owner, "published" if data.approve else "returned", data.note)
    return share_view(item, db.get(Account, item.account_id).display_name)


@router.post("/{share_id}/withdraw")
def withdraw_share(share_id: AidId, owner: Owner, db: DB):
    actor, item = share_required(db, owner, share_id)
    if item.account_id != owner and actor.role not in ("admin", "reviewer"):
        raise HTTPException(403, "只有提交人或审核人员可以撤回共享。")
    if item.status not in ("pending", "published"):
        raise HTTPException(409, "此提交目前无需撤回。")
    change_status(db, item, owner, "withdrawn", "")
    return share_view(item, db.get(Account, item.account_id).display_name)


def change_status(db: DB, item: WorkspaceShare, owner: int, target: str, note: str):
    result = db.execute(update(WorkspaceShare).where(WorkspaceShare.id == item.id, WorkspaceShare.status == item.status)
                        .values(status=target))
    if not result.rowcount:
        raise HTTPException(409, "提交状态已更新。")
    db.add(WorkspaceShareEvent(share_id=item.id, actor_id=owner, action=target, note=note, created_at=now()))
    db.commit()
