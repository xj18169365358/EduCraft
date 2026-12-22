from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .knowledge import document_info, latest_checks, now, passage_info
from .knowledge_models import KnowledgeDocument, KnowledgePassage
from .teaching_models import TeachingCase, TeachingChainVersion


TEMPLATE_KEY = "summer-quatrain"
TITLE = "《夏日绝句》"
SCOPE = "小学语文 · 六三学制第二学段（3～4年级）"
NODE_DETAILS = {
    "goal": ("教学目标", ()),
    "activity": ("教学活动", ("goal",)),
    "assessment": ("课堂评价", ("goal", "activity")),
}
NodeKey = Literal["goal", "activity", "assessment"]


class ChainError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


class LinkInput(BaseModel):
    passage_id: Annotated[int, Field(gt=0)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class NodeInput(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
    links: Annotated[list[LinkInput], Field(max_length=6)]
    confirm_alignment: bool = False

    @model_validator(mode="after")
    def distinct_passages(self):
        if len({item.passage_id for item in self.links}) != len(self.links):
            raise ValueError("同一项只能关联一次同一段摘录。")
        return self


class ChainInput(BaseModel):
    textbook_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    learner_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    nodes: dict[NodeKey, NodeInput]

    @model_validator(mode="after")
    def complete_chain(self):
        if self.nodes.keys() != NODE_DETAILS.keys():
            raise ValueError("课例需要教学目标、教学活动和课堂评价。")
        return self


class UpdateChain(ChainInput):
    base_version: Annotated[int, Field(ge=1)]


def existing_case(db: Session, owner: int) -> TeachingCase | None:
    return db.scalar(select(TeachingCase).where(
        TeachingCase.account_id == owner, TeachingCase.template_key == TEMPLATE_KEY,
    ))


def revision(db: Session, case: TeachingCase, version: int | None = None) -> TeachingChainVersion:
    saved = db.get(TeachingChainVersion, (case.id, case.current_version if version is None else version))
    if not saved:
        raise ChainError("找不到该版本的依据链。", 404)
    return saved


def reference_rows(db: Session, ids: set[int]) -> dict:
    if not ids:
        return {}
    rows = db.execute(select(KnowledgePassage, KnowledgeDocument).join(KnowledgeDocument).where(KnowledgePassage.id.in_(ids)))
    return {passage.id: (passage, doc) for passage, doc in rows}


def suitable(passage: KnowledgePassage, doc: KnowledgeDocument) -> bool:
    return (passage.review_status == "verified" and passage.stage in {"all", "primary"}
            and doc.kind == "curriculum" and doc.subject in {"chinese", "general"} and doc.region == "national")


def evidence_options(db: Session) -> list[dict]:
    rows = db.execute(select(KnowledgePassage, KnowledgeDocument).join(KnowledgeDocument).where(
        KnowledgePassage.review_status == "verified", KnowledgePassage.stage.in_(["all", "primary"]),
        KnowledgeDocument.kind == "curriculum", KnowledgeDocument.subject.in_(["chinese", "general"]),
        KnowledgeDocument.region == "national",
    ).order_by(KnowledgeDocument.subject, KnowledgePassage.id)).all()
    latest = latest_checks(db, {doc.id for _, doc in rows}, successful_only=True)
    return [
        {"document": document_info(doc), "passage": passage_info(passage, doc)}
        for passage, doc in rows if doc.id not in latest or latest[doc.id].status != "changed"
    ]


def build_chain(db: Session, data: ChainInput, previous: dict | None = None) -> dict:
    looked_up = reference_rows(db, {link.passage_id for node in data.nodes.values() for link in node.links})
    latest = latest_checks(db, {doc.id for _, doc in looked_up.values()}, successful_only=True)
    nodes = {}
    for key, proposed in data.nodes.items():
        before = previous["nodes"][key] if previous else {"content": "", "links": []}
        before_links = {item["passage"]["id"]: item for item in before["links"]}
        links = []
        for item in proposed.links:
            saved = before_links.get(item.passage_id)
            if saved:
                link = dict(saved)
            else:
                row = looked_up.get(item.passage_id)
                if not row or not suitable(*row) or (row[1].id in latest and latest[row[1].id].status == "changed"):
                    raise ChainError("只能新关联适用于小学语文的已核验课标摘录。", 422)
                passage, doc = row
                link = {
                    "passage": passage_info(passage, doc), "document": document_info(doc),
                    "document_sha256": doc.sha256, "entry_key": passage.entry_key,
                }
            unchanged = (saved and before["content"] == proposed.content and saved["reason"] == item.reason)
            link["alignment"] = ("confirmed" if proposed.confirm_alignment else
                                 saved["alignment"] if unchanged else "pending")
            link["reason"] = item.reason
            links.append(link)
        nodes[key] = {"content": proposed.content, "links": links}
    return {"textbook_note": data.textbook_note, "learner_note": data.learner_note, "nodes": nodes}


def create_example(db: Session, owner: int) -> TeachingCase:
    existing = existing_case(db, owner)
    if existing:
        return existing
    required = {
        "official:chinese-2022:reading-aloud": "reading",
        "official:chinese-2022:poetry": "poetry",
    }
    passages = db.scalars(select(KnowledgePassage).where(KnowledgePassage.entry_key.in_(required)))
    ids = {required[row.entry_key]: row.id for row in passages}
    if len(ids) != len(required):
        raise ChainError("请先到知识检索导入官方资料，再载入小学语文示例。")
    reading, poetry = ids["reading"], ids["poetry"]
    data = ChainInput(nodes={
        "goal": NodeInput(
            content="学生能用普通话正确、流利、有感情地朗读《夏日绝句》，并选择诗中一处词句，结合朗读体验说明自己的理解。",
            links=[
                LinkInput(passage_id=reading, reason="第1项直接支持正确、流利、有感情地朗读课文。"),
                LinkInput(passage_id=poetry, reason="第4项支持通过诵读体验情感、领悟诗文大意。选择一句作解释是本课的可观察表现。"),
            ], confirm_alignment=True,
        ),
        "activity": NodeInput(
            content="先独立诵读，再选一句最想重读的诗句。与同桌比较两种读法，用诗中词句说明停顿或重音的选择，然后重读并交流体会。",
            links=[LinkInput(passage_id=poetry, reason="第4项支持用诵读体会情感、领悟大意。同桌比较和停顿讨论是本课的实施建议。")],
            confirm_alignment=True,
        ),
        "assessment": NodeInput(
            content="学生朗读所选诗句，提交一张课末说明卡，写出所选词句及自己的理解。教师观察朗读是否清楚流利、情感是否自然，并记录说明是否能结合所选词句。",
            links=[
                LinkInput(passage_id=reading, reason="以第1项提供的朗读表现作为观察方向。"),
                LinkInput(passage_id=poetry, reason="说明卡用来观察是否体会情感、理解诗意。课标该项支持学习方向，说明卡和判据是课例设计。"),
            ], confirm_alignment=True,
        ),
    })
    chain = build_chain(db, data)
    statement = insert(TeachingCase).values(account_id=owner, template_key=TEMPLATE_KEY, title=TITLE, current_version=1)
    inserted = db.execute(statement.on_conflict_do_nothing(index_elements=[TeachingCase.account_id, TeachingCase.template_key])).rowcount
    case = existing_case(db, owner)
    if inserted:
        db.add(TeachingChainVersion(case_id=case.id, number=1, saved_at=now(), chain=chain))
    db.commit()
    return case


def save_chain(db: Session, case: TeachingCase, data: UpdateChain) -> TeachingChainVersion:
    earlier = revision(db, case)
    message = "依据链已有更新版本。请重新打开最新版本后再保存。"
    if earlier.number != data.base_version:
        raise ChainError(message)
    chain = build_chain(db, data, earlier.chain)
    if chain == earlier.chain:
        return earlier
    number = earlier.number + 1
    changed = db.execute(update(TeachingCase).where(
        TeachingCase.id == case.id, TeachingCase.current_version == earlier.number,
    ).values(current_version=number)).rowcount
    if not changed:
        raise ChainError(message)
    saved = TeachingChainVersion(case_id=case.id, number=number, saved_at=now(), chain=chain)
    db.add(saved)
    db.commit()
    return saved


def view_chain(db: Session, case: TeachingCase, saved: TeachingChainVersion) -> dict:
    chain = saved.chain
    rows = reference_rows(db, {link["passage"]["id"] for node in chain["nodes"].values() for link in node["links"]})
    doc_ids = {doc.id for _, doc in rows.values()}
    known_changes = latest_checks(db, doc_ids, successful_only=True)
    last_checks = latest_checks(db, doc_ids)
    result = {}
    for key, (label, depends_on) in NODE_DETAILS.items():
        node = chain["nodes"][key]
        display_links = []
        for link in node["links"]:
            row = rows.get(link["passage"]["id"])
            status = "verified"
            if not row or not suitable(*row) or row[0].entry_key != link["entry_key"] or row[1].sha256 != link["document_sha256"]:
                status = "unavailable"
            elif row[1].id in known_changes and known_changes[row[1].id].status == "changed":
                status = "changed"
            elif link["alignment"] == "pending":
                status = "needs_review"
            check = last_checks.get(link["document"]["id"])
            display_links.append({**link, "status": status, "latest_check_unavailable": bool(check and check.status == "unavailable")})

        gaps = []
        if not any(item["status"] == "verified" for item in display_links):
            gaps.append("本项缺少可用的已核验课标关联。")
        if key == "goal":
            gaps.append("教师填写的教材版本及课文页码尚未核验。" if chain["textbook_note"]
                        else "教材版次、单元和课文页码待教师确认。")
        if key == "activity":
            if not chain["learner_note"]:
                gaps.append("未提供真实学情，活动难度和分组方式待教师确认。")
            gaps.append("具体课堂组织方式暂无已核验的研究依据。")
        if key == "assessment":
            gaps.append("具体评价工具及判据暂无直接课标条文支持，属于本课例的评价设计。")
        result[key] = {"label": label, "depends_on": list(depends_on), "content": node["content"],
                       "links": display_links, "gaps": gaps}
    return {"title": case.title, "scope": SCOPE, "version": saved.number, "saved_at": saved.saved_at,
            "textbook_note": chain["textbook_note"], "learner_note": chain["learner_note"], "nodes": result}
