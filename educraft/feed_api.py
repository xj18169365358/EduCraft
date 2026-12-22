from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .api import DB, Owner, Reviewer
from .feed_models import FeedCandidate, KnowledgeFeed
from .feeds import FeedError, fetch, official_url, scan_feed
from .knowledge import latest_checks, now
from .knowledge_models import KnowledgeDocument, KnowledgePassage
from .monitor import in_hours
from .models import Account


router = APIRouter(prefix="/api/knowledge/feeds")
RecordId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class FeedInput(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2083)]
    method: Literal["html", "rss", "api"] = "html"
    keyword: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    hours: Literal[0, 24, 168, 336] = 0

    @field_validator("url")
    @classmethod
    def allowlisted(cls, url: str) -> str:
        if not official_url(url):
            raise ValueError("请输入当前受支持的政府网站 HTTPS 来源地址。")
        return url


class FrequencyInput(BaseModel):
    hours: Literal[0, 24, 168, 336]


class CandidateReview(BaseModel):
    confirmed: Literal[True]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


def feed_view(item: KnowledgeFeed):
    return {key: getattr(item, key) for key in ("id", "title", "url", "method", "keyword", "hours",
                                               "next_check", "last_check", "last_success", "status", "detail")}


def candidate_view(item: FeedCandidate):
    return {key: getattr(item, key) for key in ("id", "feed_id", "title", "url", "status", "detected_at",
                                               "downloaded_at", "file_format", "document_id", "note", "approved_at", "approved_by")}


def find_feed(db: DB, feed_id: RecordId) -> KnowledgeFeed:
    item = db.get(KnowledgeFeed, feed_id)
    if not item:
        raise HTTPException(404, "找不到该官方公告来源。")
    return item


def find_candidate(db: DB, candidate_id: RecordId) -> FeedCandidate:
    item = db.get(FeedCandidate, candidate_id)
    if not item:
        raise HTTPException(404, "找不到该候选资料。")
    return item


@router.get("")
def list_feeds(_owner: Owner, db: DB):
    feeds = db.scalars(select(KnowledgeFeed).order_by(KnowledgeFeed.title))
    candidates = db.scalars(select(FeedCandidate).order_by(FeedCandidate.detected_at.desc(), FeedCandidate.title).limit(200))
    return {"feeds": [feed_view(item) for item in feeds], "candidates": [candidate_view(item) for item in candidates]}


@router.post("", status_code=201)
def create_feed(data: FeedInput, _owner: Reviewer, db: DB):
    if data.method == "html" and not data.keyword:
        raise HTTPException(422, "监测网页时请填写标题关键词，以便聚焦目标资料。")
    item = KnowledgeFeed(id=uuid4().hex, **data.model_dump(), next_check=in_hours(data.hours) if data.hours else None)
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "相同地址、方式和关键词的监测来源已存在。") from None
    return feed_view(item)


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: RecordId, _owner: Owner, db: DB):
    return candidate_view(find_candidate(db, candidate_id))


@router.post("/candidates/{candidate_id}/obtain")
def obtain_candidate(candidate_id: RecordId, _owner: Reviewer, db: DB):
    item = find_candidate(db, candidate_id)
    if item.status != "detected":
        raise HTTPException(409, "这条候选资料的状态已更新。")
    try:
        received = fetch(item.url, listing=False)
    except FeedError as error:
        raise HTTPException(502, str(error)) from None
    row = db.execute(update(FeedCandidate).where(FeedCandidate.id == item.id, FeedCandidate.status == "detected").values(
        status="downloaded", downloaded_at=now(), **received._asdict(),
    )).rowcount
    if not row:
        raise HTTPException(409, "候选资料已由另一页面处理。")
    db.commit()
    return candidate_view(item)


@router.post("/candidates/{candidate_id}/approve")
def approve_candidate(candidate_id: RecordId, data: CandidateReview, owner: Reviewer, db: DB):
    item = find_candidate(db, candidate_id)
    document = db.get(KnowledgeDocument, item.document_id) if item.document_id else None
    if item.status != "pending" or not document or (document.source_profile or {}).get("metadata_status") != "verified":
        raise HTTPException(422, "请先登记候选资料，并核对原始出处和版本。")
    verified = db.scalar(select(KnowledgePassage.id).where(
        KnowledgePassage.document_id == document.id, KnowledgePassage.review_status == "verified",
    ).limit(1))
    if not verified:
        raise HTTPException(422, "至少核对一条摘录后才可批准入库。")
    check = latest_checks(db, {document.id}, successful_only=True).get(document.id)
    if check and check.status == "changed":
        raise HTTPException(409, "原文在资料核对后有变化。请核实新版本再批准。")
    if not db.execute(update(FeedCandidate).where(FeedCandidate.id == item.id, FeedCandidate.status == "pending")
                      .values(status="indexed", note=data.note, approved_at=now(), approved_by=db.get(Account, owner).display_name)).rowcount:
        raise HTTPException(409, "候选审核状态已更新。")
    db.commit()
    return candidate_view(item)


@router.put("/{feed_id}/schedule")
def schedule_feed(feed_id: RecordId, data: FrequencyInput, _owner: Reviewer, db: DB):
    item = find_feed(db, feed_id)
    item.hours = data.hours
    if item.status != "running":
        item.next_check = in_hours(data.hours) if data.hours else None
    db.commit()
    return feed_view(item)


@router.post("/{feed_id}/check")
def check_feed(feed_id: RecordId, _owner: Reviewer, db: DB):
    item = find_feed(db, feed_id)
    if not scan_feed(db, item):
        raise HTTPException(409, "此公告来源已有一次正在执行的检查。")
    return feed_view(item)
