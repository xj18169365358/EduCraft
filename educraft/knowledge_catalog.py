"""Versioned bibliographic sources and a distinct metadata-review workflow."""

from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.sqlite import insert

from .api import DB, Owner, Reviewer
from .feed_models import FeedCandidate
from .knowledge import document_info, normalized, now
from .knowledge_models import KnowledgeDocument
from .models import Account
from .net import https_link
from .official_cases import REPORTS
from .planning import GRADES


router = APIRouter(prefix="/api/knowledge/catalog")
Kind = Literal["textbook", "research", "case", "curriculum", "policy"]
Origin = Literal["official", "publisher", "academic", "teacher_authorized", "ai_simulation"]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=180)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=700)]
Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
ALLOWED_ORIGINS = {"textbook": {"official", "publisher", "teacher_authorized"},
                   "research": {"academic", "publisher"}, "case": {"official", "teacher_authorized", "ai_simulation"},
                   "curriculum": {"official"}, "policy": {"official"}}


class SourceProfile(BaseModel):
    kind: Kind
    origin: Origin
    title: Required
    organization: Required
    edition: Required
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2040)] = ""
    subject: Literal["general", "chinese", "math", "english", "science", "geography", "other"] = "general"
    region: Literal["national", "beijing", "other", "international"] = "national"
    region_note: Short = ""
    stage: Literal["all", "primary", "middle"] = "all"
    grade: Short = ""
    school_system: Short = ""
    volume: Short = ""
    unit: Short = ""
    topic: Short = ""
    keywords: Short = ""
    author: Short = ""
    reported_date: Short = ""
    implementation: Short = ""
    identifier: Short = ""
    method: Long = ""
    applicability: Long = ""
    use_note: Long = ""
    excerpt_permission: bool = False
    file_format: Literal["pdf", "html"] = "html"
    page_count: Annotated[int, Field(ge=1, le=5000)] | None = None
    replaces: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,70}$")] | None = None
    candidate_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")] | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        if value and (not https_link(value) or urlsplit(value).fragment):
            raise ValueError("请填写不带页码锚点的 HTTPS 原始网址。")
        return value


class ReviewProfile(BaseModel):
    compared_with_source: Literal[True]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


BOOKS_URL = "https://basic.smartedu.cn/tchMaterial"
SEED = [
    ("reference-renjiao-chinese-four-upper", SourceProfile(
        kind="textbook", origin="official", title="义务教育教科书 · 语文四年级上册",
        organization="人民教育出版社", edition="目录标注根据2022年版课程标准修订，印次待核",
        url=BOOKS_URL, subject="chinese", stage="primary", grade="四年级", volume="上册", keywords="人教版 小学语文",
        use_note="仅保存已查看的电子教材目录信息。ISBN、实际印次和具体课文页码需对照手中教材。",
    )),
    ("reference-renjiao-chinese-four-lower", SourceProfile(
        kind="textbook", origin="official", title="义务教育教科书 · 语文四年级下册",
        organization="人民教育出版社", edition="目录条目，具体版次与印次待核",
        url=BOOKS_URL, subject="chinese", stage="primary", grade="四年级", volume="下册", keywords="人教版 小学语文",
        use_note="仅保存已查看的电子教材目录信息。课文或教材正文需按使用权限和实际印次复核。",
    )),
    ("reference-black-wiliam-1998", SourceProfile(
        kind="research", origin="academic", title="Assessment and Classroom Learning",
        organization="Assessment in Education: Principles, Policy & Practice", edition="第 5 卷第 1 期，第 7–74 页",
        url="https://doi.org/10.1080/0969595980050102", region="international",
        author="Paul Black、Dylan Wiliam", reported_date="1998", identifier="10.1080/0969595980050102",
        keywords="教育评价 课堂评价 形成性评价",
        applicability="阶段 0 通过 Crossref 复核书目信息。研究方法、结论及适用范围待查阅原文。",
        use_note="保留书目和 DOI 链接，全文或摘录授权待核验。",
    )),
]
DOC_FIELDS = ("kind", "title", "organization", "edition", "url", "subject", "region", "file_format", "page_count")


def document_record(data: SourceProfile, document_id: str, *, seed: bool = False):
    fields = data.model_dump()
    profile = {key: value for key, value in fields.items() if key not in DOC_FIELDS}
    profile.update(metadata_status="verified" if seed else "pending", reviewed_at=None,
                   reviewer="阶段 0 调研" if seed else None,
                   review_note="已核对报告记载的目录或 DOI 元数据。" if seed else "")
    return {**{key: fields[key] for key in DOC_FIELDS}, "id": document_id, "source_profile": profile,
            "sha256": "", "effect_note": "原文版本及效力依具体核验记录。", "imported_at": now()}


@router.get("")
def catalog(owner: Owner, db: DB, q: Annotated[str, Query(max_length=120)] = "", kind: Kind | Literal[""] = ""):
    origin = KnowledgeDocument.source_profile["origin"].as_string()
    statement = select(KnowledgeDocument).where(origin.is_not(None))
    if kind:
        statement = statement.where(KnowledgeDocument.kind == kind)
    profile_terms = ("author", "grade", "volume", "identifier", "keywords", "unit", "topic", "region_note", "reported_date")
    # Search short text in a local account's bibliographic records, with wildcard characters taken literally.
    fields = [KnowledgeDocument.title, KnowledgeDocument.organization, KnowledgeDocument.edition,
              *[KnowledgeDocument.source_profile[key].as_string() for key in profile_terms]]
    for term in normalized(q).split():
        statement = statement.where(or_(*(func.lower(field).contains(term, autoescape=True) for field in fields)))
    documents = db.scalars(statement.order_by(KnowledgeDocument.imported_at.desc(), KnowledgeDocument.title).limit(151)).all()
    return {"documents": [document_info(doc) for doc in documents[:150]], "more": len(documents) > 150}


@router.post("/import-references")
def import_seed(_owner: Reviewer, db: DB):
    count = 0
    for document_id, data in SEED:
        statement = insert(KnowledgeDocument).values(**document_record(data, document_id, seed=True))
        count += db.execute(statement.on_conflict_do_nothing(index_elements=[KnowledgeDocument.id])).rowcount
    db.commit()
    return {"added": count}


@router.post("/import-cases")
def import_cases(_owner: Reviewer, db: DB):
    count = 0
    for lesson, report in REPORTS.items():
        profile = SourceProfile(
            kind="case", origin="official", subject="science", title=report.title,
            organization="中国载人航天工程网", edition=f"天宫课堂{lesson} · 官方活动报道",
            url=report.url, reported_date=report.date, author=report.teachers, topic=report.topics,
            keywords="科学 公开课 天宫课堂 太空授课 实验观察",
            applicability="小学与初中科学备课参考。可用于讨论实验现象和观察条件。报道未指定配套教材版次或具体年级。",
            use_note="仅登记活动信息与出处。未收录课堂实录、影像或报道正文，课堂成效未评估。",
        )
        record = document_record(profile, f"case-tiangong-{report.date}")
        record["sha256"] = report.sha256
        record["source_profile"].update(metadata_status="verified", reviewer="公开课目录核对",
                                        review_note="2026-12-23 对照中国载人航天官方网站核对日期、授课人和实验主题。")
        statement = insert(KnowledgeDocument).values(**record)
        count += db.execute(statement.on_conflict_do_nothing(index_elements=[KnowledgeDocument.id])).rowcount
    db.commit()
    return {"added": count}


@router.post("", status_code=201)
def create(data: SourceProfile, owner: Owner, db: DB):
    if data.origin not in ALLOWED_ORIGINS[data.kind]:
        raise HTTPException(422, "所选材料类型与来源类别不符。")
    if data.origin == "ai_simulation":
        if data.excerpt_permission or data.url:
            raise HTTPException(422, "模拟案例可以保存说明及用途，原始出处和引文审核不适用于模拟材料。")
    elif not data.url:
        raise HTTPException(422, "请填写原始出处的网址。")
    if data.kind in ("policy", "curriculum") and not (urlsplit(data.url).hostname or "").endswith(".gov.cn"):
        raise HTTPException(422, "课标或政策请登记政府网站上的原始出处。")
    if data.region == "other" and not data.region_note:
        raise HTTPException(422, "请写明具体省、市或区县。")
    if data.kind == "textbook" and not (data.subject != "general" and data.grade in GRADES.get(data.stage, ()) and data.volume):
        raise HTTPException(422, "请为教材选择匹配的学段、年级、学科和册次。")
    if data.excerpt_permission and not data.use_note:
        raise HTTPException(422, "录入正文节选前，请写明权限或许可依据。")
    if (data.file_format == "pdf") != bool(data.page_count):
        raise HTTPException(422, "请为 PDF 填写总页数。网页请留空。")
    if data.replaces:
        prior = db.get(KnowledgeDocument, data.replaces)
        if not prior or prior.kind != data.kind or prior.subject != data.subject or prior.region != data.region:
            raise HTTPException(422, "先前版本应是同类、同学科及同地区的在库资料。")
        if data.region == "other" and (prior.source_profile or {}).get("region_note") != data.region_note:
            raise HTTPException(422, "请核对先前版本的具体地区。")
    candidate = db.get(FeedCandidate, data.candidate_id) if data.candidate_id else None
    if data.candidate_id and (not candidate or candidate.status != "downloaded" or candidate.url != data.url
                              or candidate.file_format != data.file_format or data.kind not in ("policy", "curriculum")):
        raise HTTPException(422, "所选候选原文须先取得，并使用候选提供的原始地址和格式登记政策或课标。")
    record = document_record(data, f"reference-{uuid4().hex}")
    record["source_profile"]["submitted_by"] = db.get(Account, owner).display_name
    if candidate:
        record["sha256"] = candidate.digest
    document = KnowledgeDocument(**record)
    db.add(document)
    if candidate:
        db.flush()
        changed = db.execute(update(FeedCandidate).where(FeedCandidate.id == candidate.id, FeedCandidate.status == "downloaded")
                             .values(document_id=document.id, status="pending")).rowcount
        if not changed:
            raise HTTPException(409, "候选资料已由另一页面处理。")
    db.commit()
    return document_info(document)


@router.post("/{document_id}/review")
def review(document_id: str, data: ReviewProfile, owner: Reviewer, db: DB):
    document = db.get(KnowledgeDocument, document_id)
    if not document or not document.source_profile:
        raise HTTPException(404, "找不到要核验的书目或来源登记。")
    profile = document.source_profile
    if profile["origin"] == "ai_simulation":
        raise HTTPException(422, "模拟案例保留模拟状态。")
    if profile["metadata_status"] == "pending":
        checked = {**profile, "metadata_status": "verified", "reviewed_at": now(),
                   "reviewer": db.get(Account, owner).display_name, "review_note": data.note}
        db.execute(update(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.source_profile["metadata_status"].as_string() == "pending",
        ).values(source_profile=checked))
        db.commit()
    return document_info(document)
