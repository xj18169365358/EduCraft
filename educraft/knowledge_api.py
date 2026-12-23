from datetime import date
from hashlib import sha256
import json
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, HttpUrl, StringConstraints, field_validator
from sqlalchemy import select, update
from starlette.concurrency import run_in_threadpool

from .api import DB, Owner, Reviewer
from .embeddings import SemanticError, semantic_search
from .knowledge import (
    CATALOG, EXPANDED_CATALOG, QUALITY_CATALOG, add_passage, check_original, document_info, find_passages, find_related, import_official, import_research, latest_checks,
    latest_policy_reviews, latest_trust_reviews, library_counts, now, passage_info, pending_publication, policies_in_period,
)
from .knowledge_models import KnowledgeCheck, KnowledgeDocument, KnowledgeMonitor, KnowledgePassage, PolicyReview, TrustReview
from .models import Account
from .monitor import schedule_apply, store_check
from .ocr import MAX_IMAGE_BYTES, OcrUnavailable, recognize_page


router = APIRouter(prefix="/api/knowledge")
Stage = Literal["all", "primary", "middle"]


def check_info(check: KnowledgeCheck | None) -> dict | None:
    if check:
        return {"status": check.status, "detail": check.detail, "checked_at": check.checked_at,
                "observed_sha256": check.observed_sha256}
    return None


def get_document(db: DB, document_id: str) -> KnowledgeDocument:
    document = db.get(KnowledgeDocument, document_id)
    if not document:
        raise HTTPException(404, "资料尚未入库，或链接有误。")
    return document


@router.get("")
def overview(_owner: Owner, db: DB):
    documents = db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.kind, KnowledgeDocument.id)).all()
    changes = latest_checks(db, {document.id for document in documents}, successful_only=True)
    return {"counts": library_counts(db), "documents": [document_info(document) for document in documents],
            "review_documents": [doc.id for doc in documents if doc.id in changes and changes[doc.id].status == "changed"]}


@router.post("/import-official")
def import_pack(_owner: Reviewer, db: DB, pack: Literal["first", "expanded", "quality"] = "first"):
    try:
        packages = {"first": CATALOG, "expanded": EXPANDED_CATALOG, "quality": QUALITY_CATALOG}
        return {**import_official(db, packages[pack]), "counts": library_counts(db)}
    except ValueError as error:
        raise HTTPException(409, str(error)) from None


@router.post("/import-research")
def import_reviewed_research(_owner: Reviewer, db: DB):
    try:
        return {**import_research(db), "counts": library_counts(db)}
    except ValueError as error:
        raise HTTPException(409, str(error)) from None


@router.get("/search")
def search(
    owner: Owner, db: DB,
    q: Annotated[str, Query(max_length=120)] = "",
    status: Literal["verified", "pending", "all"] = "verified",
    kind: Literal["", "curriculum", "policy", "textbook", "research", "case"] = "",
    subject: Literal["", "general", "chinese", "math", "english", "science", "geography", "other"] = "",
    region: Literal["", "national", "beijing", "other", "international"] = "",
    stage: Literal["", "primary", "middle"] = "",
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    method: Literal["keyword", "related", "semantic"] = "keyword",
    policy_state: Literal["", "current", "revised", "repealed", "expired", "pending"] = "",
    published_from: date | None = None,
    published_to: date | None = None,
):
    if published_from and published_to and published_from > published_to:
        raise HTTPException(422, "发布起始日期不能晚于结束日期。")
    policy_ids = policies_in_period(db, published_from, published_to)
    related = []
    if method == "semantic":
        if status != "verified":
            raise HTTPException(422, "语义检索只使用已核验摘录。")
        try:
            matches, more = semantic_search(db, owner, q, kind, subject, region, stage, offset, policy_state, policy_ids)
        except SemanticError as error:
            raise HTTPException(422, str(error)) from None
    elif method == "related":
        (matches, more), related = find_related(db, q, status, kind, subject, region, stage, offset, policy_state, policy_ids)
    else:
        matches, more = find_passages(db, q, status, kind, subject, region, stage, offset, policy_state=policy_state, policy_ids=policy_ids)
    checks = latest_checks(db, {doc.id for _, doc in matches}, successful_only=True)
    trusts = latest_trust_reviews(db, {doc.id for _, doc in matches})
    unpublished = pending_publication(db, {doc.id for _, doc in matches})
    policy_reviews = latest_policy_reviews(db, {doc.id for _, doc in matches if doc.kind == "policy"})
    return {"more": more, "related": related, "results": [
        {**passage_info(passage, doc), "document": document_info(doc),
         "source_changed": doc.id in checks and checks[doc.id].status == "changed",
         "trust_classification": trusts[doc.id].classification if doc.id in trusts else None,
         "publication_pending": doc.id in unpublished,
         "policy_classification": policy_reviews[doc.id].classification if doc.id in policy_reviews else
         "pending" if doc.kind == "policy" else None}
        for passage, doc in matches
    ]}


@router.get("/documents/{document_id}")
def document_detail(document_id: str, _owner: Owner, db: DB):
    document = get_document(db, document_id)
    passages = db.scalars(select(KnowledgePassage).where(KnowledgePassage.document_id == document.id).order_by(KnowledgePassage.id))
    last_success = latest_checks(db, {document.id}, successful_only=True).get(document.id)
    recent = db.scalars(select(KnowledgeCheck).where(KnowledgeCheck.document_id == document.id)
                       .order_by(KnowledgeCheck.id.desc()).limit(8))
    monitor = db.get(KnowledgeMonitor, document.id)
    policy_history = db.scalars(select(PolicyReview).where(PolicyReview.document_id == document.id)
                                .order_by(PolicyReview.id.desc()).limit(10)).all()
    trust_history = db.scalars(select(TrustReview).where(TrustReview.document_id == document.id)
                               .order_by(TrustReview.id.desc()).limit(10)).all()
    return {
        **document_info(document),
        "passages": [passage_info(passage, document) for passage in passages],
        "last_check": check_info(latest_checks(db, {document.id}).get(document.id)),
        "last_success": check_info(last_success),
        "checks": [check_info(check) for check in recent],
        "baseline_sha256": document.sha256,
        "source_changed": bool(last_success and last_success.status == "changed"),
        "monitor": {"hours": monitor.interval_hours, "next_check": monitor.next_check} if monitor else None,
        "policy_review": policy_review_info(policy_history[0]) if policy_history else None,
        "policy_history": [policy_review_info(review) for review in policy_history],
        "trust_history": [trust_view(review) for review in trust_history],
        "publication_pending": document.id in pending_publication(db, {document.id}),
    }


@router.get("/documents/{document_id}/compare-version")
def compare_version(document_id: str, _owner: Owner, db: DB):
    current = get_document(db, document_id)
    prior_id = (current.source_profile or {}).get("replaces")
    prior = db.get(KnowledgeDocument, prior_id) if prior_id else None
    if not prior:
        raise HTTPException(404, "尚未关联可对照的先前版本。")
    rows = db.scalars(select(KnowledgePassage).where(
        KnowledgePassage.document_id.in_((current.id, prior.id)), KnowledgePassage.review_status == "verified",
    ).order_by(KnowledgePassage.id)).all()
    before, after = {}, {}
    for passage in rows:
        is_prior = passage.document_id == prior.id
        (before if is_prior else after).setdefault(passage.section, []).append(passage_info(passage, prior if is_prior else current))
    differences = [
        {"section": section, "before": before.get(section, []), "after": after.get(section, [])}
        for section in dict.fromkeys([*before, *after])
        if [item["body"] for item in before.get(section, [])] != [item["body"] for item in after.get(section, [])]
    ]
    return {"previous": document_info(prior), "current": document_info(current), "differences": differences,
            "previous_count": sum(map(len, before.values())), "current_count": sum(map(len, after.values()))}


@router.post("/documents/{document_id}/check")
def check_document(document_id: str, _owner: Reviewer, db: DB):
    document = get_document(db, document_id)
    check = store_check(db, document.id, check_original(document))
    db.commit()
    return check_info(check)


class ScheduleInput(BaseModel):
    hours: Literal[0, 24, 168, 336]


@router.put("/documents/{document_id}/monitor")
def schedule(document_id: str, data: ScheduleInput, _owner: Reviewer, db: DB):
    document = get_document(db, document_id)
    if data.hours and not document.sha256:
        raise HTTPException(422, "此登记还没有校对过的原文指纹，请通过来源页面人工检查。")
    monitor = schedule_apply(db, document, data.hours)
    return {"hours": monitor.interval_hours, "next_check": monitor.next_check} if monitor else None


class PolicyReviewInput(BaseModel):
    classification: Literal["current", "revised", "repealed", "expired", "pending"]
    basis: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
    basis_url: HttpUrl

    @field_validator("basis_url")
    @classmethod
    def official_url(cls, url: HttpUrl) -> HttpUrl:
        parsed = urlsplit(str(url))
        if url.scheme != "https" or url.username or url.password or not (parsed.hostname or "").endswith(".gov.cn"):
            raise ValueError("请填写可核对的政府网站 HTTPS 来源。")
        return url


def policy_review_info(review: PolicyReview | None) -> dict | None:
    if not review:
        return None
    return {key: getattr(review, key) for key in ("classification", "basis", "basis_url", "reviewer", "reviewed_at")}


class TrustInput(BaseModel):
    classification: Literal["accepted", "pending", "unavailable", "superseded", "disputed"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
    basis_url: HttpUrl

    @field_validator("basis_url")
    @classmethod
    def safe_origin(cls, url: HttpUrl) -> HttpUrl:
        if url.scheme != "https" or url.username or url.password:
            raise ValueError("请填写可核对且不含登录信息的 HTTPS 地址。")
        return url


def trust_view(review: TrustReview):
    return {key: getattr(review, key) for key in ("classification", "note", "basis_url", "reviewer", "reviewed_at")}


@router.post("/documents/{document_id}/trust-review", status_code=201)
def review_trust(document_id: str, data: TrustInput, owner: Reviewer, db: DB):
    document = get_document(db, document_id)
    if data.classification == "accepted" and document.source_profile and (
        document.source_profile["metadata_status"] != "verified" or document.source_profile["origin"] == "ai_simulation"
    ):
        raise HTTPException(422, "请先完成该原始资料的来源和版本核验。")
    entry = TrustReview(document_id=document.id, **data.model_dump(mode="json"),
                        reviewer=db.get(Account, owner).display_name, reviewed_at=now())
    db.add(entry)
    db.commit()
    return trust_view(entry)


@router.post("/documents/{document_id}/policy-review", status_code=201)
def review_policy(document_id: str, data: PolicyReviewInput, owner: Reviewer, db: DB):
    document = get_document(db, document_id)
    if document.kind != "policy":
        raise HTTPException(422, "政策效力记录适用于政策文件。")
    if document.source_profile and document.source_profile["metadata_status"] != "verified":
        raise HTTPException(422, "请先核验此政策的发布机关、版本和原始网址。")
    review = PolicyReview(document_id=document.id, **data.model_dump(mode="json"),
                          reviewer=db.get(Account, owner).display_name, reviewed_at=now())
    db.add(review)
    db.commit()
    return policy_review_info(review)


class PassageInput(BaseModel):
    section: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
    stage: Stage = "all"
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
    pdf_page: Annotated[int, Field(ge=1)] | None = None
    print_page: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] | None = None
    anchor: Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)] | None = None


@router.post("/documents/{document_id}/passages", status_code=201)
def import_passage(document_id: str, data: PassageInput, _owner: Owner, db: DB):
    document = get_document(db, document_id)
    profile = document.source_profile
    if profile:
        if (profile["metadata_status"] != "verified" or not profile["excerpt_permission"]
                or profile["origin"] == "ai_simulation"):
            raise HTTPException(422, "录入摘录需要先核验书目信息，并在登记中记录正文节选使用权限。")
        if profile["stage"] != "all" and data.stage != profile["stage"]:
            raise HTTPException(422, "摘录学段需与这份资料的登记范围一致。")
    fields = data.model_dump()
    if document.file_format == "pdf":
        if not data.pdf_page or data.pdf_page > (document.page_count or 0) or data.anchor:
            raise HTTPException(422, f"请填写有效的 PDF 页码（1–{document.page_count}）。")
        fields["print_page"] = data.print_page or None
        fields["anchor"] = None
    else:
        if data.pdf_page is not None or data.print_page:
            raise HTTPException(422, "网页摘录请填写条款名称和定位短语。")
        fields["anchor"] = data.anchor or data.body[:38]
        fields["print_page"] = None

    fingerprint = sha256(json.dumps([document.id, fields], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    key = f"local:{fingerprint}"
    add_passage(db, document, key, fields)
    record = db.scalar(select(KnowledgePassage).where(KnowledgePassage.entry_key == key))
    db.commit()
    return passage_info(record, document)


class ReviewInput(BaseModel):
    compared_with_original: Literal[True]


@router.post("/documents/{document_id}/ocr")
async def ocr_page(document_id: str, request: Request, _owner: Owner, db: DB):
    document = get_document(db, document_id)
    if document.source_profile and not (document.source_profile["excerpt_permission"]
                                        and document.source_profile["metadata_status"] == "verified"):
        raise HTTPException(422, "请先核验书目信息并登记节选权限，再识别与该来源有关的扫描页。")
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "扫描图片需小于 6 MB。")
        content.extend(chunk)
    try:
        text = await run_in_threadpool(recognize_page, bytes(content))
    except OcrUnavailable as error:
        raise HTTPException(422, str(error)) from None
    return {"text": text, "review_status": "pending"}


@router.post("/passages/{passage_id}/verify")
def verify_passage(passage_id: int, _data: ReviewInput, owner: Reviewer, db: DB):
    passage = db.get(KnowledgePassage, passage_id)
    if not passage:
        raise HTTPException(404, "找不到这条摘录。")
    document = get_document(db, passage.document_id)
    check = latest_checks(db, {document.id}, successful_only=True).get(document.id)
    if check and check.status == "changed" and passage.review_status == "pending":
        raise HTTPException(409, "官方页面已发生变化，请先复核并建立新版本，再确认这条摘录。")
    db.execute(update(KnowledgePassage).where(
        KnowledgePassage.id == passage_id, KnowledgePassage.review_status == "pending",
    ).values(review_status="verified", reviewed_at=now(), reviewed_by=db.get(Account, owner).display_name))
    db.commit()
    return passage_info(passage, document)
