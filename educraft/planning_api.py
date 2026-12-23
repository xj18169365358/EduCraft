import json
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, select
from starlette.concurrency import run_in_threadpool

from .api import DB, Owner
from .credentials import key_for
from .materials import MAX_UPLOAD, SUPPORTED, parse_material
from .models import ModelReviewer, ModelSettings
from .planning import (
    ChainError, NewPlan, PlanId, PlanKey, Section, UpdatePlan, chosen_path, create_custom_plan,
    create_plan, find_plan, live_evidence, plan_version, plan_view, plans_for, save_plan,
)
from .planning_export import docx_export, evidence_html, pdf_export
from .planning_models import LessonPlan, LessonPlanVersion
from .planning_suggestions import draft_paths, model_suggestion, offline_suggestion, redact, suggestion_context, validate_model


router = APIRouter(prefix="/api/planning")


def plan_required(db: DB, owner: Owner, key: PlanId):
    plan = find_plan(db, owner, key)
    if not plan:
        raise HTTPException(404, "找不到这份教案。")
    return plan


@router.get("")
def overview(owner: Owner, db: DB):
    return plans_for(db, owner)


@router.post("", status_code=201)
def create_custom(data: NewPlan, owner: Owner, db: DB):
    try:
        plan = create_custom_plan(db, owner, data)
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None
    return plan_view(db, plan, plan_version(db, plan))


@router.post("/{key}", status_code=201)
def create(key: PlanKey, owner: Owner, db: DB):
    try:
        plan = create_plan(db, owner, key)
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None
    return plan_view(db, plan, plan_version(db, plan))


@router.get("/{key}")
def read(key: PlanId, owner: Owner, db: DB, version: Annotated[int | None, Query(ge=1)] = None):
    plan = plan_required(db, owner, key)
    try:
        return plan_view(db, plan, plan_version(db, plan, version))
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None


@router.put("/{key}")
def write(key: PlanId, data: UpdatePlan, owner: Owner, db: DB):
    plan = plan_required(db, owner, key)
    try:
        saved = save_plan(db, plan, data)
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None
    return plan_view(db, plan, saved)


@router.get("/{key}/versions")
def versions(key: PlanId, owner: Owner, db: DB):
    plan = plan_required(db, owner, key)
    rows = db.execute(select(LessonPlanVersion.number, LessonPlanVersion.saved_at).where(
        LessonPlanVersion.plan_id == plan.id,
    ).order_by(LessonPlanVersion.number.desc())).all()
    return [{"version": number, "saved_at": saved_at} for number, saved_at in rows]


@router.delete("/{key}", status_code=204)
def remove(key: PlanId, owner: Owner, db: DB, version: Annotated[int, Query(ge=1)]):
    plan = plan_required(db, owner, key)
    removed = db.execute(delete(LessonPlan).where(
        LessonPlan.id == plan.id, LessonPlan.account_id == owner, LessonPlan.current_version == version,
    )).rowcount
    if not removed:
        raise HTTPException(409, "教案已经更新，请查看最新版本后再确认删除。")
    db.commit()
    return Response(status_code=204)


@router.get("/{key}/paths/{path}")
def pathway(key: PlanKey, path: str, owner: Owner, db: DB):
    try:
        return chosen_path(db, plan_required(db, owner, key), path)
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None


class SuggestionInput(BaseModel):
    section: Section
    mode: Literal["offline", "model", "collaborate"] = "offline"
    api_key: SecretStr = Field(default=SecretStr(""), max_length=512)
    reviewer_key: SecretStr = Field(default=SecretStr(""), max_length=512)
    allow_cloud: bool = False
    include_local_context: bool = False
    output: Literal["paragraph", "paths"] = "paragraph"
    base_version: Annotated[int | None, Field(ge=1)] = None


@router.post("/{key}/suggestions")
def suggestion(key: PlanId, data: SuggestionInput, owner: Owner, db: DB):
    plan = plan_required(db, owner, key)
    if data.mode == "offline":
        if data.output == "paths":
            raise HTTPException(422, "生成两条待审路径需要启用模型。")
        return {"text": offline_suggestion(key, data.section), "label": "离线备课参考", "origin": "offline"}
    settings = db.get(ModelSettings, owner)
    reviewer = db.get(ModelReviewer, owner) if data.mode == "collaborate" else None
    saved = plan_version(db, plan)
    if data.base_version is not None and data.base_version != saved.number:
        raise HTTPException(409, "教案已在其他窗口更新，请打开最新版后再生成。")
    evidence = live_evidence(db, saved)
    quotes = [item["passage"]["body"] for item in evidence["references"] if item.get("public_quote") and item["status"] == "verified"]
    provider = settings.provider if settings else "disabled"
    model = settings.model if settings else ""
    if data.mode == "collaborate" and (not reviewer or reviewer.provider == "disabled"):
        raise HTTPException(422, "请先在模型设置中选定复核模型。")
    if data.include_local_context and (provider != "ollama" or (reviewer and reviewer.provider != "ollama")):
        raise HTTPException(422, "教材节选和班级观察只能发送给全部在本机运行的模型。")
    if data.section == "textbook_analysis" and data.output == "paragraph":
        if not saved.data.get("textbook_confirmed") or not saved.data.get("material_excerpt"):
            raise HTTPException(422, "请先核对教材版本、册次和单元，补充有权使用的节选后保存。")
        if not data.include_local_context:
            raise HTTPException(422, "具体教材解读使用本机模型。请勾选使用已保存的教材节选。")
    if reviewer and (reviewer.provider, reviewer.model) == (provider, model):
        raise HTTPException(422, "协作复核请使用另一个模型。")
    access = key_for(db, owner, provider, data.api_key.get_secret_value().strip())
    explicit_review = data.reviewer_key.get_secret_value().strip()
    review_access = key_for(db, owner, reviewer.provider, explicit_review or (access if reviewer.provider == provider else "")) if reviewer else ""
    context = suggestion_context(key, data.section, quotes, saved.data, data.include_local_context)
    if data.output == "paths":
        context.update(section="教学路径比较", 课时分钟数=saved.data["duration"])
        if data.include_local_context and saved.data.get("goals"):
            context["已保存的教学目标"] = redact(saved.data["goals"][:1000])
    try:
        validate_model(provider, model, access, data.allow_cloud)
        if reviewer:
            validate_model(reviewer.provider, reviewer.model, review_access, data.allow_cloud)
        if data.output == "paths":
            paths = draft_paths(provider, model, access, context)
            text = json.dumps(paths, ensure_ascii=False)
        else:
            text = model_suggestion(provider, model, access, context)
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None
    content = {"paths": paths} if data.output == "paths" else {"text": text}
    result = {**content, "label": "AI 设计建议，需教师复核", "origin": "ai"}
    if reviewer:
        try:
            result["review"] = model_suggestion(reviewer.provider, reviewer.model, review_access, context, text)
        except ChainError as error:
            result["review_error"] = str(error)
    return result


@router.post("/{key}/material")
async def material(key: PlanId, request: Request, owner: Owner, db: DB, name: Annotated[str, Query(max_length=200)]):
    plan_required(db, owner, key)
    kind = Path(name).suffix.lower()
    if kind not in SUPPORTED:
        raise HTTPException(415, "请上传 TXT、DOCX 或可提取文字的 PDF。")
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_UPLOAD:
            raise HTTPException(413, "请选择不超过 6 MB 的资料文件。")
        content.extend(chunk)
    extracted = await run_in_threadpool(parse_material, kind, bytes(content))
    if "error" in extracted:
        raise HTTPException(422, extracted["error"])
    return extracted


@router.get("/{key}/export/{file_type}")
def export(key: PlanId, file_type: Literal["docx", "pdf", "html"], owner: Owner, db: DB,
           version: Annotated[int | None, Query(ge=1)] = None):
    plan = plan_required(db, owner, key)
    try:
        saved = plan_version(db, plan, version)
        view = plan_view(db, plan, saved)
        data, media_type = {
            "docx": (docx_export, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            "pdf": (pdf_export, "application/pdf"),
            "html": (evidence_html, "text/html"),
        }[file_type]
        content = data(view)
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    title = view["data"]["title"] if view["custom"] else key
    safe_title = "".join(char for char in title if char.isalnum() or char in "-_ ").strip()[:80] or "教案"
    label = "依据链" if file_type == "html" else "教案"
    filename = quote(f"EduCraft-{safe_title}-{label}-v{saved.number}.{file_type}")
    return Response(content=content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="EduCraft-plan-v{saved.number}.{file_type}"; filename*=UTF-8\'\'{filename}',
    })
