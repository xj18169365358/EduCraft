from functools import lru_cache
import json
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .knowledge import (
    ARCHIVED_POLICY, document_info, latest_checks, latest_policy_reviews, latest_trust_reviews,
    now, passage_info, pending_publication,
)
from .knowledge_models import KnowledgeDocument, KnowledgePassage
from .material_models import PrivateMaterial
from .lesson_alignment import check_alignments, pending_reviews, worked_alignments
from .planning_models import LessonPlan, LessonPlanVersion
from .teaching import ChainError, create_example, revision, view_chain


STARTERS = Path(__file__).parent / "data" / "lesson_starters.json"
PlanKey = Literal["summer-quatrain", "linear-equation", "directions", "paper-bridge", "neighborhood-map"]
PlanId = Annotated[str, StringConstraints(pattern=r"^(summer-quatrain|linear-equation|directions|paper-bridge|neighborhood-map|lesson-[0-9a-f]{32})$")]
Subject = Literal["chinese", "math", "english", "science", "geography", "other"]
SUBJECT_LABELS = {"chinese": "语文", "math": "数学", "english": "英语", "science": "科学", "geography": "地理", "other": "其他学科"}
GRADES = {"primary": ("一年级", "二年级", "三年级", "四年级", "五年级", "六年级"),
          "middle": ("七年级", "八年级", "九年级")}
EVIDENCE_USES = {
    "goals": "教学目标", "focus": "教材与重难点", "research": "教育理论", "strategy": "教学策略",
    "activities": "教学活动", "assessment": "课堂评价",
}
Section = Literal["textbook_analysis", "learning_assumptions", "goals", "focus", "questions", "assessment", "resources"]
SECTION_LABELS = {
    "textbook_analysis": "教材与教学内容解读", "learning_assumptions": "学情假设和课前核对",
    "goals": "教学目标", "focus": "教学重点与难点", "questions": "课堂问题链",
    "assessment": "课堂评价", "resources": "教学资源与实施条件",
}
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1600)]


class Activity(BaseModel):
    name: ShortText = ""
    minutes: Annotated[int, Field(ge=1, le=180)] = 5
    teacher: LongText = ""
    learner: LongText = ""
    outcome: LongText = ""
    risk: LongText = ""


class EvidenceChoice(BaseModel):
    passage_id: Annotated[int, Field(gt=0)]
    use: Literal["goals", "focus", "research", "strategy", "activities", "assessment"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class GoalAlignment(BaseModel):
    goal: ShortText = ""
    activity: ShortText = ""
    task: LongText = ""
    criterion: LongText = ""
    passage_ids: Annotated[list[Annotated[int, Field(gt=0, le=2**63 - 1)]], Field(max_length=16)] = Field(default_factory=list)


class PlanData(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    grade: ShortText
    subject: Subject | None = None
    school_system: Literal["", "six-three", "five-four", "other"] = ""
    region: Literal["national", "beijing", "other"] = "national"
    region_name: ShortText = ""
    lesson_type: ShortText = ""
    duration: Annotated[int, Field(ge=1, le=180)] = 40
    textbook: ShortText = ""
    volume: ShortText = ""
    unit: ShortText = ""
    textbook_confirmed: bool = False
    textbook_ref: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,70}$")] | None = None
    audience: ShortText = ""
    material_excerpt: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = ""
    material_file: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")] | None = None
    prior_knowledge: LongText = ""
    learning_experience: LongText = ""
    observed_difficulties: LongText = ""
    learning_assumptions: LongText = ""
    textbook_analysis: LongText = ""
    goals: LongText = ""
    focus: LongText = ""
    questions: LongText = ""
    resources: LongText = ""
    assessment: LongText = ""
    teacher_check: ShortText = ""
    pathway: ShortText = ""
    activity_origin: Literal["", "ai"] = ""
    generated_path_note: LongText = ""
    suggestion_origins: dict[Section, Literal["offline", "ai"]] = Field(default_factory=dict)
    activities: Annotated[list[Activity], Field(max_length=12)]
    citations: Annotated[list[EvidenceChoice], Field(max_length=16)] = Field(default_factory=list)
    alignments: Annotated[list[GoalAlignment], Field(max_length=12)] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_citations(self):
        pairs = {(item.passage_id, item.use) for item in self.citations}
        if len(pairs) != len(self.citations):
            raise ValueError("同一段原文在同一环节只能关联一次。")
        if any(len(set(row.passage_ids)) != len(row.passage_ids) for row in self.alignments):
            raise ValueError("一个目标下不能重复关联同一摘录。")
        if self.region == "other" and not self.region_name:
            raise ValueError("请选择或填写适用地区。")
        if self.textbook_confirmed and not (self.textbook and self.volume and self.unit):
            raise ValueError("核对教材前请填写教材及版本、册次和单元。")
        return self


class NewPlan(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    subject: Subject
    grade: ShortText


class UpdatePlan(BaseModel):
    base_version: Annotated[int, Field(ge=1)]
    data: PlanData
    refresh_evidence: bool = False
    confirm_goal: Annotated[int, Field(ge=0, lt=12)] | None = None


@lru_cache(maxsize=1)
def starter_catalog() -> dict:
    return json.loads(STARTERS.read_text(encoding="utf-8"))


def plans_for(db: Session, owner: int) -> list[dict]:
    plans = {item.template_key: item for item in db.scalars(
        select(LessonPlan).where(LessonPlan.account_id == owner).order_by(LessonPlan.id.desc()))}
    result = []
    for key, starter in starter_catalog().items():
        plan = plans.pop(key, None)
        saved = plan_version(db, plan) if plan else None
        result.append({"key": key, "title": saved.data["title"] if saved else starter["title"],
                       "scope": starter["scope"], "subject": starter["subject"],
                       "current_version": saved.number if saved else None, "custom": False})
    for key, plan in plans.items():
        saved = plan_version(db, plan)
        result.append({"key": key, "title": saved.data["title"], "scope": saved.data["grade"],
                       "subject": SUBJECT_LABELS[saved.data["subject"]], "current_version": saved.number, "custom": True})
    return result


def find_plan(db: Session, owner: int, key: str) -> LessonPlan | None:
    return db.scalar(select(LessonPlan).where(LessonPlan.account_id == owner, LessonPlan.template_key == key))


def plan_version(db: Session, plan: LessonPlan, version: int | None = None) -> LessonPlanVersion:
    item = db.get(LessonPlanVersion, (plan.id, version if version is not None else plan.current_version))
    if not item:
        raise ChainError("找不到这个教案版本。", 404)
    return item


def chosen_path(db: Session, plan: LessonPlan, path: str) -> dict:
    key = plan.template_key
    starter = starter_catalog()[key]
    if path not in starter["paths"]:
        raise ChainError("没有找到这个教学路径。", 404)
    return {"id": path, "description": starter["paths"][path], "activities": starter["activities"][path],
            "alignments": worked_alignments(db, key, path, plan_version(db, plan).evidence)}


def sample_evidence(db: Session, lesson: str) -> dict:
    starter = starter_catalog()[lesson]
    keys = starter["references"]
    rows = db.execute(select(KnowledgePassage, KnowledgeDocument).join(KnowledgeDocument).where(
        KnowledgePassage.entry_key.in_(keys), KnowledgePassage.review_status == "verified",
    )).all()
    if len(rows) != len(keys):
        pack = "地理扩展课标" if lesson == "neighborhood-map" else "首批官方资料"
        raise ChainError(f"请先到知识检索导入或更新{pack}，载入示例所需的已核验课标摘录。")
    index = {passage.entry_key: (passage, document) for passage, document in rows}
    references = [{
        "use": use, "reason": reason, "document": document_info(index[key][1]),
        "passage": passage_info(*index[key]), "sha256": index[key][1].sha256,
        "alignment": "verified", "public_quote": True,
    } for key, (use, reason) in keys.items()]
    return {"chain_version": None, "references": references, "gaps": starter.get("gaps", [])}


def snapshot_evidence(db: Session, owner: int, key: str) -> dict:
    if key != "summer-quatrain":
        return sample_evidence(db, key)
    case = create_example(db, owner)
    chain = view_chain(db, case, revision(db, case))
    references = []
    gaps = []
    for item in chain["nodes"].values():
        if not item["links"]:
            gaps.append(f"{item['label']}在所选依据链中缺少关联。")
        for link in item["links"]:
            references.append({"use": item["label"], "reason": link["reason"], "document": link["document"],
                               "passage": link["passage"], "sha256": link["document_sha256"],
                               "alignment": link["status"], "public_quote": link["entry_key"].startswith("official:")})
    return {"chain_version": chain["version"], "references": references, "gaps": gaps}


def grade_stage(grade: str, school_system: str = "") -> str:
    if grade == "六年级" and school_system == "five-four":
        return "middle"
    for stage, grades in GRADES.items():
        if grade in grades:
            return stage
    raise ChainError("请选择小学一年级至初中九年级。", 422)


def custom_evidence(db: Session, data: PlanData, earlier: LessonPlanVersion | None = None, *, supplement: bool = False) -> dict:
    stage = grade_stage(data.grade, data.school_system)
    if data.subject is None or data.pathway:
        raise ChainError("请选择学科。自建教案的课堂流程由教师编辑。", 422)
    ids = {item.passage_id for item in data.citations}
    rows = db.execute(select(KnowledgePassage, KnowledgeDocument).join(KnowledgeDocument).where(
        KnowledgePassage.id.in_(ids),
    )).all() if ids else []
    passages = {passage.id: (passage, document) for passage, document in rows}
    checked = latest_checks(db, {doc.id for _, doc in rows}, successful_only=True)
    unpublished = pending_publication(db, {doc.id for _, doc in rows})
    trusts = latest_trust_reviews(db, {doc.id for _, doc in rows})
    policies = latest_policy_reviews(db, {doc.id for _, doc in rows if doc.kind == "policy"})
    previous = {(item["passage"]["id"], item["use"]): item for item in earlier.evidence["references"]
                if not supplement or item.get("supplement")} if earlier else {}
    references = []
    for item in data.citations:
        use = EVIDENCE_USES[item.use]
        old_reference = previous.get((item.passage_id, use))
        pair = passages.get(item.passage_id)
        if old_reference:
            doc_info = old_reference["document"]
            passage_stage = old_reference["passage"]["stage"]
        elif pair:
            doc_info = document_info(pair[1])
            passage_stage = pair[0].stage
        else:
            raise ChainError("所选摘录不存在。请从知识库重新选择。", 422)
        if doc_info["subject"] not in ("general", data.subject) or passage_stage not in ("all", stage):
            raise ChainError("所选摘录与教案的学科或学段不符。请移除该关联，或调整教案的年级和学科。", 422)
        quote = old_reference["passage"] if old_reference else passage_info(*pair)
        if quote.get("grades") and data.grade not in quote["grades"]:
            raise ChainError("这条学业质量描述对应" + "、".join(quote["grades"]) + "，请按实际年级重新选择。", 422)
        if doc_info["kind"] == "policy" and doc_info["region"] not in ("national", data.region):
            raise ChainError("地方政策的适用地区与教案不符。请调整地区或移除此依据。", 422)
        if doc_info["kind"] == "policy" and doc_info["region"] == "other" and (doc_info.get("source_profile") or {}).get("region_note") != data.region_name:
            raise ChainError("请核对地方政策与教案填写的具体省、市或区县。", 422)
        if item.use == "research" and doc_info["kind"] != "research":
            raise ChainError("教育理论关联需要已核验的研究摘录。", 422)
        choice = {"use": use, "reason": item.reason}
        if old_reference:
            references.append({**old_reference, **choice})
            continue
        passage, document = pair
        if (passage.review_status != "verified" or document.id in unpublished
                or (document.id in checked and checked[document.id].status == "changed")):
            raise ChainError("新增关联需要已核验且未检测到来源变化的摘录。", 422)
        if document.id in policies and policies[document.id].classification in ARCHIVED_POLICY:
            raise ChainError("此政策版本已修订、废止或失效。请核对并选择适用的新版本。", 422)
        if document.id in trusts and trusts[document.id].classification != "accepted":
            raise ChainError("此来源的可信度需要复核，暂时无法新增关联。", 422)
        references.append({
            **choice, "document": document_info(document), "passage": passage_info(passage, document),
            "sha256": document.sha256, "alignment": "verified",
            "public_quote": passage.entry_key.startswith("official:"),
        })
    linked = {item.use for item in data.citations}
    gaps = [f"{EVIDENCE_USES[use]}缺少直接来源，当前设计待教师复核。"
            for use in ("goals", "activities", "assessment") if use not in linked]
    book = textbook_snapshot(db, data, earlier)
    if not (data.textbook_confirmed and data.material_excerpt):
        gaps.append("缺少教材版本或有权使用的节选，教材层依据待补。")
    if not any((data.prior_knowledge, data.learning_experience, data.observed_difficulties)):
        gaps.append("缺少教师记录的实际学情，学情假设需在课前核对。")
    return {"chain_version": None, "references": references, "gaps": gaps, **({"textbook": book} if book else {})}


def textbook_snapshot(db: Session, data: PlanData, earlier: LessonPlanVersion | None) -> dict | None:
    if not data.textbook_ref:
        return None
    prior = earlier.evidence.get("textbook") if earlier else None
    if prior and prior["id"] == data.textbook_ref:
        record = prior
    else:
        document = db.get(KnowledgeDocument, data.textbook_ref)
        if not document or document.kind != "textbook":
            raise ChainError("找不到可关联的教材目录。", 422)
        record = document_info(document)
    profile = record["source_profile"] or {}
    if (profile.get("metadata_status") != "verified" or record["subject"] != data.subject
            or profile.get("grade") != data.grade):
        raise ChainError("请选择已核对并与教案学科、年级一致的教材。", 422)
    if data.textbook_confirmed and profile.get("volume") and profile["volume"] != data.volume:
        raise ChainError("填写的册次与关联目录不一致，请核对册次或更换目录。", 422)
    return record


def create_custom_plan(db: Session, owner: int, request: NewPlan) -> LessonPlan:
    data = PlanData(**request.model_dump(), activities=[])
    evidence = custom_evidence(db, data)
    plan = LessonPlan(account_id=owner, template_key=f"lesson-{uuid4().hex}", current_version=1)
    db.add(plan)
    db.flush()
    db.add(LessonPlanVersion(plan_id=plan.id, number=1, saved_at=now(), data=data.model_dump(), evidence=evidence))
    db.commit()
    return plan


def create_plan(db: Session, owner: int, key: str) -> LessonPlan:
    existing = find_plan(db, owner, key)
    if existing:
        return existing
    starter = starter_catalog()[key]
    evidence = snapshot_evidence(db, owner, key)
    initial_path = next(iter(starter["paths"]))
    data = PlanData(title=starter["title"], pathway=initial_path, activities=starter["activities"][initial_path],
                    alignments=worked_alignments(db, key, initial_path, evidence), **starter["common"])
    statement = insert(LessonPlan).values(account_id=owner, template_key=key, current_version=1)
    inserted = db.execute(statement.on_conflict_do_nothing(index_elements=[LessonPlan.account_id, LessonPlan.template_key])).rowcount
    plan = find_plan(db, owner, key)
    if inserted:
        db.add(LessonPlanVersion(plan_id=plan.id, number=1, saved_at=now(), data=data.model_dump(), evidence=evidence))
    db.commit()
    return plan


def starter_evidence(db: Session, plan: LessonPlan, request: UpdatePlan, earlier: LessonPlanVersion) -> dict:
    starter = starter_catalog()[plan.template_key]
    data = request.data
    if (data.grade not in starter["grades"] or data.subject is not None
            or (data.pathway and data.pathway not in starter["paths"])):
        raise ChainError("示例的学科固定，请选择适用年级和教学路径。", 422)
    base = snapshot_evidence(db, plan.account_id, plan.template_key) if request.refresh_evidence else earlier.evidence
    original = [ref for ref in base["references"] if not ref.get("supplement")]
    scoped = data.model_copy(update={"subject": starter["subject_id"], "pathway": ""})
    extra = custom_evidence(db, scoped, earlier, supplement=True)
    for item in extra["references"]:
        if any(item["passage"]["id"] == ref["passage"]["id"] and item["use"] in ref["use"].split("、")
               for ref in original):
            raise ChainError("该摘录已由示例关联到此环节。请移除重复选择或改选其他用途。", 422)
    # Refresh only the example. Teacher additions retain the snapshot they were attached to.
    return {"chain_version": base["chain_version"], "gaps": base["gaps"],
            "references": [*original, *({**item, "supplement": True} for item in extra["references"])],
            **({"textbook": extra["textbook"]} if "textbook" in extra else {})}


def save_plan(db: Session, plan: LessonPlan, request: UpdatePlan) -> LessonPlanVersion:
    earlier = plan_version(db, plan)
    conflict = "教案已有更新的保存版本。请先核对最新版本，再合并你的修改。"
    if request.base_version != earlier.number:
        raise ChainError(conflict)
    starter = starter_catalog().get(plan.template_key)
    if starter:
        evidence = starter_evidence(db, plan, request, earlier)
    else:
        evidence = custom_evidence(db, request.data, earlier)
    evidence = bind_material(db, plan.account_id, request.data, earlier, evidence)
    data = request.data.model_dump()
    before = PlanData.model_validate(earlier.data).model_dump()
    pending = pending_reviews(before, data, earlier.evidence.get("pending_goals", []))
    reviews = {str(i): record for i, row in enumerate(data["alignments"])
               if i not in pending and i < len(before["alignments"]) and before["alignments"][i] == row
               and (record := earlier.evidence.get("goal_reviews", {}).get(str(i)))}
    if (starter and data["pathway"] and data["pathway"] != before["pathway"]
            and data["activities"] == starter["activities"][data["pathway"]]
            and data["alignments"] == worked_alignments(db, plan.template_key, data["pathway"], evidence)
            and all(data[k] == starter["common"].get(k, "") for k in ("goals", "assessment", "grade", "school_system"))):
        pending = []
    if (index := request.confirm_goal) is not None:
        if data != before or request.refresh_evidence or index not in pending:
            raise ChainError("请保存修改，再对照当前版本的原文逐项复核。", 409)
        clean = {**live_evidence(db, earlier), "pending_goals": []}
        if check_alignments(data, clean)[index]["warnings"]:
            raise ChainError("请先补齐活动、任务和可用原文，再确认关联。", 422)
        pending.remove(index)
        reviews[str(index)] = {"version": earlier.number + 1, "at": now()}
    if reviews:
        evidence = {**evidence, "goal_reviews": reviews}
    if pending:
        evidence = {**evidence, "pending_goals": pending}
    if data == before and evidence == earlier.evidence:
        return earlier
    number = earlier.number + 1
    changed = db.execute(update(LessonPlan).where(
        LessonPlan.id == plan.id, LessonPlan.current_version == earlier.number,
    ).values(current_version=number)).rowcount
    if not changed:
        raise ChainError(conflict)
    saved = LessonPlanVersion(plan_id=plan.id, number=number, saved_at=now(), data=data, evidence=evidence)
    db.add(saved)
    db.commit()
    return saved


def bind_material(db: Session, owner: int, data: PlanData, earlier: LessonPlanVersion, evidence: dict) -> dict:
    evidence = {key: value for key, value in evidence.items() if key != "material_original"}
    if not data.material_file:
        return evidence
    original = earlier.evidence.get("material_original")
    if original and original["id"] == data.material_file:
        return {**evidence, "material_original": original}
    record = db.get(PrivateMaterial, data.material_file)
    if not record or record.account_id != owner:
        raise ChainError("所选私有资料已不在你的文件库。请重新选择。", 422)
    return {**evidence, "material_original": {"id": record.id, "name": record.name, "sha256": record.sha256}}


def live_evidence(db: Session, saved: LessonPlanVersion) -> dict:
    references = saved.evidence["references"]
    ids = {ref["passage"]["id"] for ref in references}
    rows = db.execute(select(KnowledgePassage, KnowledgeDocument).join(KnowledgeDocument).where(KnowledgePassage.id.in_(ids))).all()
    index = {passage.id: (passage, doc) for passage, doc in rows}
    changes = latest_checks(db, {doc.id for _, doc in rows}, successful_only=True)
    latest = latest_checks(db, {doc.id for _, doc in rows})
    policies = latest_policy_reviews(db, {doc.id for _, doc in rows if doc.kind == "policy"})
    unpublished = pending_publication(db, {doc.id for _, doc in rows})
    trusts = latest_trust_reviews(db, {doc.id for _, doc in rows})
    displayed = []
    for ref in references:
        pair = index.get(ref["passage"]["id"])
        status = ref["alignment"]
        if (not pair or pair[0].review_status != "verified" or pair[0].body != ref["passage"]["body"]
                or pair[1].id != ref["document"]["id"] or pair[1].sha256 != ref["sha256"]):
            status = "unavailable"
        elif pair[1].id in changes and changes[pair[1].id].status == "changed":
            status = "changed"
        elif pair[1].id in unpublished:
            status = "needs_review"
        checked = latest.get(ref["document"]["id"])
        if checked and checked.status == "unavailable" and status == "verified":
            status = "needs_review"
        doc_id = ref["document"]["id"]
        validity = policies[doc_id].classification if doc_id in policies else "pending" if ref["document"]["kind"] == "policy" else None
        if status == "verified" and validity and validity != "current":
            status = "needs_review"
        trust = trusts.get(doc_id)
        if trust and trust.classification != "accepted" and status == "verified":
            status = "needs_review"
        displayed.append({**ref, "status": status, "access": checked.status if checked else "unchecked",
                          "policy_classification": validity, "trust_classification": trust.classification if trust else None,
                          "trust_note": trust.note if trust else ""})
    return {**saved.evidence, "references": displayed}


def plan_view(db: Session, plan: LessonPlan, saved: LessonPlanVersion) -> dict:
    starter = starter_catalog().get(plan.template_key)
    evidence = live_evidence(db, saved)
    if original := evidence.get("material_original"):
        record = db.get(PrivateMaterial, original["id"])
        evidence["material_original"] = {**original, "available": bool(record and record.account_id == plan.account_id)}
    data = PlanData.model_validate(saved.data)
    values = data.model_dump()
    evidence["goal_checks"] = check_alignments(values, evidence)
    example = None
    if starter and not data.alignments and data.pathway in starter["paths"]:
        rows = worked_alignments(db, plan.template_key, data.pathway, evidence)
        example = {"rows": rows, "checks": check_alignments({**values, "alignments": rows}, evidence)}
    evidence["layers"] = evidence_layers(data, evidence)
    evidence["gaps"] = [*evidence["gaps"], *unsupported_suggestions(data, evidence)]
    if starter and data.school_system == "five-four":
        evidence["gaps"].append("本示例按六三学制设计，请对照五四学制的学段要求重新核对课标关联。")
    return {"key": plan.template_key, "custom": starter is None,
            "subject_id": starter["subject_id"] if starter else data.subject,
            "subject": starter["subject"] if starter else SUBJECT_LABELS[data.subject],
            "scope": starter["scope"] if starter else ("小学" if grade_stage(data.grade, data.school_system) == "primary" else "初中"),
            "grades": starter["grades"] if starter else [grade for group in GRADES.values() for grade in group],
            "paths": starter["paths"] if starter else {}, "saved_at": saved.saved_at,
            "version": saved.number, "current_version": plan.current_version, "data": values,
            "goal_example": example, "evidence": evidence, "quality": quality_findings(values, evidence)}


def unsupported_suggestions(data: PlanData, evidence: dict) -> list[str]:
    verified = [ref for ref in evidence["references"] if ref["status"] == "verified"]
    missing = []
    for field, origin in data.suggestion_origins.items():
        if origin != "ai" or not getattr(data, field):
            continue
        if field == "textbook_analysis" and data.textbook_confirmed and data.material_excerpt:
            continue
        label = EVIDENCE_USES.get(field)
        if not label or not any(label in ref["use"] for ref in verified):
            missing.append(SECTION_LABELS[field])
    if data.activity_origin == "ai" and not any("教学活动" in ref["use"] for ref in verified):
        missing.append("教学活动")
    return [f"{name} · AI 设计建议，尚无直接来源支持。" for name in missing]


def evidence_layers(data: PlanData, evidence: dict) -> list[dict]:
    refs = evidence["references"]
    indexes_by_kind = {}
    for index, ref in enumerate(refs):
        indexes_by_kind.setdefault(ref["document"]["kind"], []).append(index)
    strategy = [index for index, ref in enumerate(refs) if "教学策略" in ref["use"]]
    activities = [index for index, ref in enumerate(refs) if "教学活动" in ref["use"]]
    assessment = [index for index, ref in enumerate(refs) if "课堂评价" in ref["use"]]
    learning = "；".join(item for item in (data.prior_knowledge, data.learning_experience, data.observed_difficulties) if item)
    book = evidence.get("textbook")
    book_note = " · ".join(filter(None, (data.textbook, data.volume, data.unit)))
    book_note = ("教师已核对版次" if data.textbook_confirmed else "版次待核对") + (f" · {book_note}" if book_note else "")
    if book:
        book_note += "。关联目录　" + " · ".join((book["organization"], book["title"], book["edition"]))
    analysis = data.textbook_analysis
    if analysis and data.suggestion_origins.get("textbook_analysis") == "ai":
        analysis = "AI 设计建议，需教师复核。" + analysis
    layers = [
        ("教材依据", book_note, indexes_by_kind.get("textbook", []), bool(data.textbook_confirmed and data.material_excerpt), "核对教材版次、册次和课文原页。"),
        ("课程标准", "", indexes_by_kind.get("curriculum", []), False, "从知识库关联适用学段及学科的课标摘录。"),
        ("教学内容依据", analysis, indexes_by_kind.get("textbook", []), bool(data.material_excerpt), "通过教材节选或章节位置说明教学内容。"),
        ("学情依据", learning, [], bool(learning), "填写来自课前任务或课堂观察的匿名学情。"),
        ("教育理论", "", indexes_by_kind.get("research", []), False, "对照研究原文，说明研究方法和适用范围。"),
        ("教学策略", data.generated_path_note, strategy, False, "说明选择该策略的理由、条件和可替代路径。"),
        ("教学活动", "", activities, False, "关联支持活动设计的原文，说明预期学生产出。"),
        ("教学评价", "", assessment, bool(data.alignments), "写明目标、活动、评价任务和达成判据的对应。"),
    ]
    return [
        {"label": label, "note": note, "references": indexes,
         "status": "有原文关联" if any(refs[i]["status"] == "verified" for i in indexes) else "教师记录待复核" if documented else "缺少可用依据",
         "action": action}
        for label, note, indexes, documented, action in layers
    ]


def quality_findings(data: dict, evidence: dict) -> list[dict]:
    refs = evidence["references"]
    verified = [ref for ref in refs if ref["status"] == "verified"]
    curriculum = [ref for ref in verified if ref["document"]["kind"] == "curriculum"]
    activities = data["activities"]
    length = sum(item["minutes"] for item in activities)
    coverage = all(any(part in ref["use"] for ref in verified) for part in ("教学目标", "教学活动", "课堂评价"))
    textbook = bool((data["textbook"] or evidence.get("textbook")) and data["material_excerpt"])
    checks = evidence["goal_checks"]
    alignment_issues = [f"第 {i} 项" for i, check in enumerate(checks, 1) if check["warnings"]]
    alignment_issue = ("尚未建立目标与评价对应。" if not checks else
                       "、".join(alignment_issues) + "需补齐或复核，请展开逐项目标查看。" if alignment_issues else
                       "请逐项核对评价判据与学习目标。")
    aligned = bool(checks and not alignment_issues)
    missing_layers = [layer["label"] for layer in evidence["layers"] if layer["status"] == "缺少可用依据"]
    complete = aligned and coverage and not evidence["gaps"] and not missing_layers
    completeness = "目标、活动和评价均有原文关联。" if complete else "有教学依据缺项，或部分来源需要复核。"
    if missing_layers:
        completeness = "待补充或复核的依据包括" + "、".join(missing_layers) + "。"
    findings = [
        ("课标一致性", "复核" if curriculum else "缺项", f"有 {len(curriculum)} 条可用课标关联。" if curriculum else "当前缺少可用的课标关联。",
         "课标摘录提供学习方向，具体教法需要教师核对。", "逐项对照引用的学段、原文和学习目标。"),
        ("教材准确性", "复核" if textbook and data["textbook_confirmed"] else "缺项",
         "教师已确认所用版次，请核对节选和解读。" if textbook and data["textbook_confirmed"] else "教材版次未确认，或缺少实际节选。",
         "样例只分析所选内容，具体单元编排以实际教材为准。", "填入教材版本、册次、单元和有权使用的必要节选。"),
        ("学情适切性", "复核" if data["prior_knowledge"] or data["observed_difficulties"] or data["learning_experience"] else "缺项", "已有教师提供的班级记录。" if data["prior_knowledge"] or data["observed_difficulties"] or data["learning_experience"] else "真实学情待补充。",
         "学情假设与已有课堂观察分别记录。", "用课前小任务或近期课堂观察补充匿名的整体情况。"),
        ("教学目标", "复核" if data["goals"] else "缺项", "检查目标是否可观察。" if data["goals"] else "需要填写教学目标。",
         "文字格式检查无法判断学生是否能够达成目标。", "把预期知识、表现或作品写成能观察的行为。"),
        ("教学活动", "通过" if activities and all(item["teacher"] and item["learner"] and item["outcome"] for item in activities) else "缺项",
         "各环节的师生活动和产出已填写。" if activities and all(item["teacher"] and item["learner"] and item["outcome"] for item in activities) else "有环节缺少活动或产出。",
         "规则检查只覆盖可见的流程结构。", "为每个环节明确教师做什么、学生做什么和留下什么。"),
        ("评价一致性", "复核" if data["assessment"] and data["goals"] and aligned else "缺项",
         alignment_issue if data["assessment"] and data["goals"] else "请填写教学目标和课堂评价。",
         "实际评价工具由教师根据目标与学情选择。", "把离堂卡、讲解或解题过程对应到每一项目标。"),
        ("教学创新性", "复核", "比较教学路径是否适合本课。", "提问、合作或情境本身无法证明教学效果。", "比较两条路径的学生产出和实施条件，再决定采用哪条。"),
        ("实际可实施性", "通过" if length == data["duration"] and data["resources"] else "缺项", f"活动合计 {length} 分钟，计划课时 {data['duration']} 分钟。",
         "时间和资源是实施检查的基本条件。", "校对用时总和并补齐所需资源，预留反馈时间。"),
        ("依据完整性", "复核" if complete else "缺项", completeness,
         "关联保留原文和页码，课堂组织和评价判据仍需教师判断。", "检查各环节的缺项，优先恢复发生变化或待复核的原文引用。"),
    ]
    if data["teacher_check"]:
        findings.append(("教师自定义检查", "复核", data["teacher_check"], "这是教师提出的检查要求。", "请结合课堂证据自行核对。"))
    return [dict(zip(("dimension", "result", "issue", "reason", "suggestion"), row)) for row in findings]
