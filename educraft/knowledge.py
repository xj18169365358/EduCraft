from datetime import UTC, date, datetime
from hashlib import sha256
from http.client import HTTPException as ProtocolError
import json
from pathlib import Path
import re
from time import monotonic
from typing import NamedTuple
from unicodedata import normalize
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener

from sqlalchemy import func, select, text
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .knowledge_models import KnowledgeCheck, KnowledgeDocument, KnowledgePassage, PolicyReview, TrustReview
from .feed_models import FeedCandidate
from .net import NoRedirect
from .official_cases import REPORTS


CATALOG = Path(__file__).parent / "data" / "official_knowledge.json"
EXPANDED_CATALOG = CATALOG.with_name("expanded_knowledge.json")
QUALITY_CATALOG = CATALOG.with_name("quality_knowledge.json")
QUALITY_GRADES = {
    "official:chinese-2022:quality-recital": ["三年级", "四年级"],
    "official:math-2022:quality-explain": ["七年级", "八年级", "九年级"],
    "official:math-2022:quality-compare": ["七年级", "八年级", "九年级"],
    "official:english-2022:quality-listen": ["五年级", "六年级"],
    "official:english-2022:quality-dialogue": ["五年级", "六年级"],
    "official:science-2022:quality-control": ["三年级", "四年级"],
    "official:science-2022:quality-design": ["五年级", "六年级"],
}
RESEARCH_CATALOG = CATALOG.with_name("reviewed_research.json")
FEEDBACK_RESEARCH_URL = "https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2019.03087/pdf"
MAX_DOCUMENT_BYTES = 64 * 1024**2
APPROVED_HOSTS = {"www.gov.cn", "www.beijing.gov.cn"}
STAGE_NAMES = {"all": "小学 初中 义务教育", "primary": "小学", "middle": "初中"}
COURSE_NOTICE = "https://www.gov.cn/zhengce/zhengceku/2022-04/21/content_5686535.htm"
CURRICULUM_IDS = {"curriculum-plan-2022", "chinese-2022", "math-2022", "english-2022", "science-2022", "geography-2022", "course-notice-2022"}
OFFICIAL_FACTS = {
    **{key: {"formed": "2022-03-25（印发通知成文）", "published": "2022-04-21", "implementation": "2022 年秋季学期",
             "reference_url": COURSE_NOTICE} for key in CURRICULUM_IDS},
    "double-reduction-2021": {"published": "2021-07-24"},
    "beijing-curriculum-2022": {"published": "2022-09-07", "identifier": "京教基二〔2022〕11号",
                                "validity_checked": "2026-12-14，原页标注现行有效"},
}
ARCHIVED_POLICY = {"revised", "repealed", "expired"}
RELATED_CONCEPTS = (
    (("诗歌朗读", "用诗句支持观点", "古诗鉴赏", "诗歌鉴赏"), ("诵读优秀诗文", "诗文大意", "联系上下文")),
    (("作业负担", "作业时间", "作业时长"), ("作业总量", "书面作业", "平均完成时间")),
    (("学习过程评价", "及时反馈", "课堂反馈", "学习反馈"), ("形成性评价", "评价建议", "过程性评价")),
    (("用未知数解决生活问题", "等式两边同减", "方程验算"), ("一元一次方程", "方程的解", "解的合理性")),
    (("做实验", "公平比较", "工程设计", "纸桥承重"), ("探究实践", "科学思维", "技术与工程")),
    (("英语交际", "英语口头互动", "用英语问路"), ("语言理解", "语言能力", "语言活动")),
)


class SourceProbe(NamedTuple):
    status: str
    detail: str
    observed_sha256: str | None = None


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def normalized(text: str) -> str:
    return " ".join(normalize("NFKC", text).casefold().split())


def search_text(document: KnowledgeDocument, fields: dict, keywords: str = "") -> str:
    profile = document.source_profile or {}
    bibliographic = [profile.get(key, "") for key in ("author", "grade", "volume", "unit", "topic", "keywords", "region_note")]
    return normalized(" ".join([
        document.title, document.organization, document.edition, fields["section"], fields["body"],
        STAGE_NAMES[fields["stage"]], keywords, *bibliographic,
    ]))


def add_passage(db: Session, document: KnowledgeDocument, entry_key: str, fields: dict, *,
                keywords: str = "", reviewed_at: str | None = None, reviewed_by: str | None = None) -> int:
    statement = insert(KnowledgePassage).values(
        document_id=document.id,
        entry_key=entry_key,
        search_text=search_text(document, fields, keywords),
        review_status="verified" if reviewed_at else "pending",
        reviewed_at=reviewed_at,
        reviewed_by=reviewed_by if reviewed_at else None,
        **fields,
    ).on_conflict_do_nothing(index_elements=[KnowledgePassage.entry_key])
    return db.execute(statement).rowcount


def import_official(db: Session, pack: Path = CATALOG) -> dict:
    return import_passage_pack(db, pack, "official", "官方资料原页校对")


def import_research(db: Session) -> dict:
    return import_passage_pack(db, RESEARCH_CATALOG, "research", "出版方论文原页校对")


def import_passage_pack(db: Session, pack: Path, prefix: str, reviewer: str) -> dict:
    catalog = json.loads(pack.read_text(encoding="utf-8"))
    inserted_documents = inserted_passages = 0
    for entry in catalog["documents"]:
        fields = {key: value for key, value in entry.items() if key != "passages"}
        statement = insert(KnowledgeDocument).values(**fields, imported_at=now()).on_conflict_do_nothing(
            index_elements=[KnowledgeDocument.id],
        )
        inserted_documents += db.execute(statement).rowcount
        document = db.get(KnowledgeDocument, fields["id"])
        if document.sha256 != fields["sha256"] or document.url != fields["url"]:
            raise ValueError("资料包的文件版本与已入库版本冲突，请先核对版本。")
        for passage in entry["passages"]:
            values = {key: value for key, value in passage.items() if key not in {"key", "keywords"}}
            inserted_passages += add_passage(
                db, document, f"{prefix}:{document.id}:{passage['key']}", values,
                keywords=passage.get("keywords", ""), reviewed_at=catalog["review_date"], reviewed_by=reviewer,
            )
    db.commit()
    return {"documents_added": inserted_documents, "passages_added": inserted_passages}


def library_counts(db: Session) -> dict:
    return {
        "documents": db.scalar(select(func.count(KnowledgeDocument.id))),
        "verified": db.scalar(select(func.count(KnowledgePassage.id)).where(KnowledgePassage.review_status == "verified")),
        "pending": db.scalar(select(func.count(KnowledgePassage.id)).where(KnowledgePassage.review_status == "pending")),
    }


def original_link(document: KnowledgeDocument, passage: KnowledgePassage) -> str:
    if passage.pdf_page is not None:
        return f"{document.url}#page={passage.pdf_page}"
    # If text fragments are unavailable, the publisher's body anchor still opens the article.
    anchor = quote(passage.anchor, safe="").replace("-", "%2D")
    if document.source_profile:
        return f"{document.url}#:~:text={anchor}"
    body = "mainText" if urlsplit(document.url).hostname == "www.beijing.gov.cn" else "UCAP-CONTENT"
    return f"{document.url}#{body}:~:text={anchor}"


def document_info(document: KnowledgeDocument) -> dict:
    payload = {key: getattr(document, key) for key in (
        "id", "title", "organization", "kind", "subject", "region", "edition", "url",
        "file_format", "page_count", "effect_note", "imported_at", "source_profile",
    )}
    return {**payload, "official_facts": OFFICIAL_FACTS.get(document.id)}


def passage_info(passage: KnowledgePassage, document: KnowledgeDocument) -> dict:
    return {
        "id": passage.id,
        "section": passage.section,
        "grades": QUALITY_GRADES.get(passage.entry_key, []),
        "stage": passage.stage,
        "body": passage.body,
        "pdf_page": passage.pdf_page,
        "print_page": passage.print_page,
        "anchor": passage.anchor,
        "review_status": passage.review_status,
        "reviewed_at": passage.reviewed_at,
        "reviewed_by": passage.reviewed_by,
        "original_url": original_link(document, passage),
    }


def policies_in_period(db: Session, start: date | None, end: date | None) -> list[str] | None:
    """Use a verified calendar day, never an import timestamp or approximate publication year."""
    if start is None and end is None:
        return None
    matches = []
    for key, profile in db.execute(select(KnowledgeDocument.id, KnowledgeDocument.source_profile)
                                   .where(KnowledgeDocument.kind == "policy")):
        raw = OFFICIAL_FACTS.get(key, {}).get("published")
        if profile and profile.get("metadata_status") == "verified":
            raw = profile.get("reported_date")
        if not raw or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            continue
        try:
            published = date.fromisoformat(raw)
        except ValueError:
            continue
        if (start is None or start <= published) and (end is None or published <= end):
            matches.append(key)
    return matches


def find_passages(db: Session, query: str, status: str, kind: str, subject: str, region: str,
                  stage: str, offset: int, page_size: int = 20, policy_state: str = "", policy_ids: list[str] | None = None):
    terms = list(dict.fromkeys(re.findall(r"[^\W_]+", normalized(query))))
    wide = [word for word in terms if len(word) >= 3]
    conditions = []
    binds = {"limit": page_size + 1, "offset": offset}
    if policy_ids is not None:
        conditions.append("d.id IN (SELECT value FROM json_each(:policy_ids))")
        binds["policy_ids"] = json.dumps(policy_ids)
    if status != "all":
        conditions.append("p.review_status = :review_status")
        binds["review_status"] = status
    if status == "verified":
        conditions.append("""NOT EXISTS (
            SELECT 1 FROM knowledge_feed_candidates AS candidate
            WHERE candidate.document_id = d.id AND candidate.status = 'pending'
        )""")
        conditions.append("""COALESCE((
            SELECT trust.classification FROM knowledge_trust_reviews AS trust
            WHERE trust.document_id = d.id ORDER BY trust.id DESC LIMIT 1
        ), 'accepted') = 'accepted'""")
    for column, value in (("kind", kind), ("subject", subject), ("region", region)):
        if value:
            conditions.append(f"d.{column} = :{column}")
            binds[column] = value
    if stage:
        conditions.append("p.stage IN ('all', :stage)")
        binds["stage"] = stage
    if policy_state:
        conditions.append("""d.kind = 'policy' AND COALESCE((
            SELECT review.classification FROM knowledge_policy_reviews AS review
            WHERE review.document_id = d.id ORDER BY review.id DESC LIMIT 1
        ), 'pending') = :policy_state""")
        binds["policy_state"] = policy_state
    for index, word in enumerate(term for term in terms if len(term) < 3):
        parameter = f"short_{index}"
        conditions.append(f"instr(p.search_text, :{parameter}) > 0")
        binds[parameter] = word

    join = ""
    order = "p.id"
    if wide:
        join = "JOIN knowledge_fts ON knowledge_fts.rowid = p.id"
        conditions.append("knowledge_fts MATCH :terms")
        binds["terms"] = " AND ".join(f'"{word}"' for word in wide)
        order = "bm25(knowledge_fts), p.id"
    if terms:
        separator = "" if all(re.fullmatch(r"[\u3400-\u9fff]+", term) for term in terms) else " "
        binds["phrase"] = separator.join(terms)
        order = f"""(
            4 * (instr(lower(coalesce(p.anchor, '')), :phrase) > 0)
            + 2 * (instr(lower(p.body), :phrase) > 0)
        ) DESC, {order}"""
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    statement = text(f"""
        SELECT p.id FROM knowledge_passages AS p
        JOIN knowledge_documents AS d ON d.id = p.document_id
        {join}{where} ORDER BY {order} LIMIT :limit OFFSET :offset
    """)
    ids = db.execute(statement, binds).scalars().all() if terms or not query.strip() else []
    if not ids:
        return [], False
    rows = db.execute(select(KnowledgePassage, KnowledgeDocument).join(KnowledgeDocument).where(
        KnowledgePassage.id.in_(ids[:page_size]),
    )).all()
    by_id = {passage.id: (passage, document) for passage, document in rows}
    return [by_id[passage_id] for passage_id in ids[:page_size]], len(ids) > page_size


def find_related(db: Session, query: str, status: str, kind: str, subject: str, region: str,
                 stage: str, offset: int, policy_state: str = "", policy_ids: list[str] | None = None):
    scope = (status, kind, subject, region, stage)
    text_query = normalized(query)
    alternates = list(dict.fromkeys(term for prompts, terms in RELATED_CONCEPTS
                                   if any(prompt in text_query for prompt in prompts)
                                   for term in terms))
    if not alternates:
        return find_passages(db, query, *scope, offset, policy_state=policy_state, policy_ids=policy_ids), []
    matches: dict[int, tuple] = {}
    unseen = False
    for word in [query, *alternates]:
        rows, more = find_passages(db, word, *scope, 0, page_size=offset + 21, policy_state=policy_state, policy_ids=policy_ids)
        unseen |= more
        for passage, doc in rows:
            matches.setdefault(passage.id, (passage, doc))
    return (list(matches.values())[offset:offset + 20], unseen or len(matches) > offset + 20), alternates


def check_original(document: KnowledgeDocument) -> SourceProbe:
    url = urlsplit(document.url)
    approved = url.netloc in APPROVED_HOSTS or (document.kind == "research" and document.url == FEEDBACK_RESEARCH_URL)
    if document.kind == "case":
        approved = any(document.url == item.url for item in REPORTS.values())
    if not document.sha256 or url.scheme != "https" or not approved or url.username or url.fragment:
        return SourceProbe("unavailable", "此地址未配置原文检查。")
    request = Request(document.url, headers={"User-Agent": "EduCraft/0.5 (source check)"})
    digest = sha256()
    size = 0
    deadline = monotonic() + 30
    try:
        with build_opener(NoRedirect()).open(request, timeout=7) as response:
            first = response.read(8192)
            expected = "application/pdf" if document.file_format == "pdf" else "text/html"
            if response.status != 200 or response.headers.get_content_type() != expected or not first:
                return SourceProbe("unavailable", "来源站点未返回可识别的原文。")
            if document.file_format == "pdf" and not first.startswith(b"%PDF-"):
                return SourceProbe("unavailable", "来源站点未返回有效的 PDF 文件。")
            chunk = first
            while chunk:
                size += len(chunk)
                if size > MAX_DOCUMENT_BYTES or monotonic() >= deadline:
                    return SourceProbe("unavailable", "本次检查达到大小或耗时限制。")
                digest.update(chunk)
                chunk = response.read(256 * 1024)
            length = response.headers.get("Content-Length")
            if length and size != int(length):
                return SourceProbe("unavailable", "来源站点的响应未传输完整。")
    except HTTPError as error:
        with error:
            return SourceProbe("unavailable", f"来源站点返回 HTTP {error.code}，请稍后重试或用浏览器查看。")
    except (OSError, ProtocolError, ValueError):
        return SourceProbe("unavailable", "暂时无法访问来源站点，请稍后重试或用浏览器查看。")
    observed = digest.hexdigest()
    if observed == document.sha256:
        return SourceProbe("unchanged", "原文与入库时的指纹一致。", observed)
    return SourceProbe("changed", "检测到文件或网页变化，请人工复核。已保存的摘录保留原校对记录。", observed)


def latest_checks(db: Session, ids: set[str], *, successful_only: bool = False) -> dict[str, KnowledgeCheck]:
    if not ids:
        return {}
    grouped = select(func.max(KnowledgeCheck.id)).where(KnowledgeCheck.document_id.in_(ids))
    if successful_only:
        grouped = grouped.where(KnowledgeCheck.status.in_(["changed", "unchanged"]))
    checks = db.scalars(select(KnowledgeCheck).where(KnowledgeCheck.id.in_(grouped.group_by(KnowledgeCheck.document_id))))
    return {check.document_id: check for check in checks}


def latest_policy_reviews(db: Session, ids: set[str]) -> dict[str, PolicyReview]:
    if not ids:
        return {}
    grouped = select(func.max(PolicyReview.id)).where(PolicyReview.document_id.in_(ids)).group_by(PolicyReview.document_id)
    reviews = db.scalars(select(PolicyReview).where(PolicyReview.id.in_(grouped)))
    return {review.document_id: review for review in reviews}


def pending_publication(db: Session, ids: set[str]) -> set[str]:
    if not ids:
        return set()
    return set(db.scalars(select(FeedCandidate.document_id).where(
        FeedCandidate.document_id.in_(ids), FeedCandidate.status == "pending",
    )))


def latest_trust_reviews(db: Session, ids: set[str]) -> dict[str, TrustReview]:
    if not ids:
        return {}
    grouped = select(func.max(TrustReview.id)).where(TrustReview.document_id.in_(ids)).group_by(TrustReview.document_id)
    return {item.document_id: item for item in db.scalars(select(TrustReview).where(TrustReview.id.in_(grouped)))}
