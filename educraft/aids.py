"""Prepare teacher-owned structured drafts from optional saved lessons."""

from functools import lru_cache
from html import escape
import json
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import and_, delete, select, update

from .aid_models import TeachingAid, TeachingAidVersion
from .api import DB, Owner
from .knowledge import now
from .net import https_link
from .planning import PlanId, find_plan, live_evidence, plan_version
from .planning_export import valid_link
from .teaching_export import STATUS_LABELS


router = APIRouter(prefix="/api/aids")
AidId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
Kind = Literal["slides", "assignment", "activity", "rubric", "reflection", "research",
               "questionnaire", "interview", "experiment", "resource"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Cell = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
MAX_ROWS = 36


class NewAid(BaseModel):
    kind: Kind
    title: Title
    lesson: PlanId | None = None


class SaveAid(BaseModel):
    base_version: Annotated[int, Field(ge=1)]
    title: Title
    intro: Cell = ""
    rows: Annotated[list[dict[str, Cell]], Field(max_length=MAX_ROWS)]


@lru_cache(maxsize=1)
def schemas():
    return json.loads((Path(__file__).parent / "data" / "teaching_aids.json").read_text(encoding="utf-8"))


def aid_required(db: DB, owner: Owner, aid_id: AidId):
    aid = db.get(TeachingAid, aid_id)
    if not aid or aid.account_id != owner:
        raise HTTPException(404, "找不到这份教学材料。")
    return aid


def revision(db: DB, aid: TeachingAid, version: int | None = None):
    saved = db.get(TeachingAidVersion, (aid.id, version or aid.current_version))
    if not saved:
        raise HTTPException(404, "找不到这份教学材料的历史版本。")
    return saved


def summary(aid: TeachingAid, saved: TeachingAidVersion) -> dict:
    return {"id": aid.id, "kind": aid.kind, "title": saved.data["title"], "version": saved.number,
            "current_version": aid.current_version, "saved_at": saved.saved_at}


def view(aid: TeachingAid, saved: TeachingAidVersion) -> dict:
    return {**summary(aid, saved), **saved.data}


def clean_rows(kind: Kind, rows: list[dict[str, str]]) -> list[dict]:
    fields = {field["id"]: field for field in schemas()[kind]["fields"]}
    cleaned = []
    for row in rows:
        if row.keys() - fields.keys():
            raise HTTPException(422, "教学材料含有当前类型不支持的字段。")
        kept = {key: value for key, value in row.items() if value}
        for key, value in kept.items():
            field = fields[key]
            if field.get("url") and not https_link(value):
                raise HTTPException(422, "请填写有效的 HTTPS 原始网页。")
            if "max" in field and (not value.isascii() or not value.isdecimal() or len(value) > 3
                                   or not 1 <= int(value) <= field["max"]):
                raise HTTPException(422, f"{field['label']}应填 1 至 {field['max']} 的整数。")
        cleaned.append(kept)
    return cleaned


@router.get("")
def overview(owner: Owner, db: DB):
    rows = db.execute(select(TeachingAid, TeachingAidVersion).join(
        TeachingAidVersion, and_(TeachingAidVersion.aid_id == TeachingAid.id,
                                 TeachingAidVersion.number == TeachingAid.current_version),
    ).where(TeachingAid.account_id == owner).order_by(TeachingAidVersion.saved_at.desc(), TeachingAid.id)).all()
    catalog = {kind: {key: schema[key] for key in ("label", "row_label", "fields")} for kind, schema in schemas().items()}
    return {"items": [summary(aid, saved) for aid, saved in rows], "catalog": catalog}


@router.post("", status_code=201)
def create(data: NewAid, owner: Owner, db: DB):
    schema = schemas()[data.kind]
    rows = list(schema["starter"])
    record = {"title": data.title, "intro": "", "rows": rows, "lesson": None, "evidence": None}
    if data.lesson:
        plan = find_plan(db, owner, data.lesson)
        if not plan:
            raise HTTPException(404, "找不到可关联的教案。")
        saved = plan_version(db, plan)
        record["lesson"] = {"key": plan.template_key, "title": saved.data["title"], "version": saved.number}
        record["evidence"] = live_evidence(db, saved)
        fields = [{"title": label, "body": saved.data[key]} for key, label in schema.get("plan_fields", {}).items() if saved.data[key]]
        if data.kind in ("activity", "slides"):
            fields += [{"title": step["name"], "body": "\n".join(value for value in (step["learner"], step["outcome"]) if value),
                        "notes": "\n".join(value for value in (step["teacher"], step["risk"]) if value),
                        **({"time": str(step["minutes"])} if data.kind == "activity" else {})}
                       for step in saved.data["activities"]]
        rows[:0] = [{key: value[:2000] for key, value in row.items() if value} for row in fields]
    aid = TeachingAid(id=uuid4().hex, account_id=owner, kind=data.kind, current_version=1)
    db.add(aid)
    db.flush()
    saved = TeachingAidVersion(aid_id=aid.id, number=1, saved_at=now(), data=record)
    db.add(saved)
    db.commit()
    return view(aid, saved)


@router.get("/{aid_id}")
def read(aid_id: AidId, owner: Owner, db: DB, version: Annotated[int | None, Query(ge=1)] = None):
    aid = aid_required(db, owner, aid_id)
    return view(aid, revision(db, aid, version))


@router.get("/{aid_id}/versions")
def versions(aid_id: AidId, owner: Owner, db: DB):
    aid = aid_required(db, owner, aid_id)
    rows = db.execute(select(TeachingAidVersion.number, TeachingAidVersion.saved_at)
                      .where(TeachingAidVersion.aid_id == aid.id).order_by(TeachingAidVersion.number.desc())).all()
    return [{"version": number, "saved_at": timestamp} for number, timestamp in rows]


@router.put("/{aid_id}")
def save(aid_id: AidId, data: SaveAid, owner: Owner, db: DB):
    aid = aid_required(db, owner, aid_id)
    earlier = revision(db, aid)
    conflict = "材料已在其他页面更新。请查看最新版本后再合并。"
    if data.base_version != earlier.number:
        raise HTTPException(409, conflict)
    payload = {**earlier.data, "title": data.title, "intro": data.intro, "rows": clean_rows(aid.kind, data.rows)}
    if payload == earlier.data:
        return view(aid, earlier)
    number = earlier.number + 1
    result = db.execute(update(TeachingAid).where(TeachingAid.id == aid.id, TeachingAid.current_version == earlier.number)
                        .values(current_version=number))
    if not result.rowcount:
        raise HTTPException(409, conflict)
    saved = TeachingAidVersion(aid_id=aid.id, number=number, saved_at=now(), data=payload)
    db.add(saved)
    db.commit()
    return view(aid, saved)


@router.delete("/{aid_id}", status_code=204)
def remove(aid_id: AidId, owner: Owner, db: DB, version: Annotated[int, Query(ge=1)]):
    aid = aid_required(db, owner, aid_id)
    result = db.execute(delete(TeachingAid).where(TeachingAid.id == aid.id, TeachingAid.current_version == version))
    if not result.rowcount:
        raise HTTPException(409, "材料已更新。请查看最新版本，再确认删除。")
    db.commit()
    return Response(status_code=204)


def escape_lines(value: str) -> str:
    return escape(value).replace("\n", "<br>")


def render_html(aid: TeachingAid, saved: TeachingAidVersion, student: bool) -> str:
    data, schema = saved.data, schemas()[aid.kind]
    sections = []
    for index, row in enumerate(data["rows"], 1):
        content = []
        for field in schema["fields"]:
            if field["id"] == "title" or (student and field.get("private")):
                continue
            if value := row.get(field["id"]):
                shown = escape_lines(value)
                if field.get("url") and https_link(value):
                    shown = f'<a href="{escape(value, quote=True)}" rel="noreferrer">{shown}</a>'
                content.append(f"<dt>{escape(field['label'])}</dt><dd>{shown}</dd>")
        heading = escape(row.get("title") or f"{schema['row_label']} {index}")
        sections.append(f"<section><h2>{heading}</h2><dl>{''.join(content)}</dl></section>")
    appendix = []
    if not student and data["lesson"]:
        lesson = data["lesson"]
        appendix.append(f"<h2>来源课例</h2><p>{escape(lesson['title'])} · 保存版本 {lesson['version']}</p>")
        for reference in data["evidence"]["references"]:
            passage = reference["passage"]
            label = f"{reference['document']['title']} · {passage['section']}"
            if passage["pdf_page"]:
                label += f" · PDF 第 {passage['pdf_page']} 页"
            source = escape(label)
            if valid_link(passage["original_url"]):
                source = f'<a href="{escape(passage["original_url"], quote=True)}" rel="noreferrer">{source}</a>'
            status = STATUS_LABELS[reference["status"]]
            appendix.append(f"<p>{source}（{status}）</p>")
        appendix.extend(f"<p>{escape(gap)}</p>" for gap in data["evidence"]["gaps"])
    audience = "学生版" if student else "教师版"
    label = f"{schema['label']} · {audience} · 保存版本 {saved.number}"
    title = escape(data["title"])
    page_break = "@media print { section { break-after:page; } }" if aid.kind == "slides" else ""
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
<meta name="referrer" content="no-referrer"><title>{title}</title>
<style>
body {{ font-family: 'Microsoft YaHei', system-ui, sans-serif; line-height: 1.65; color: #142d2b; margin: 0 auto; max-width: 48rem; padding: 1.5rem; overflow-wrap:anywhere; }}
header {{ border-bottom: 3px solid #327269; margin-bottom: 1.5rem; }} h1, h2 {{ line-height: 1.25; }}
section {{ border: 1px solid #cbdcd8; margin: 1rem 0; padding: 1.2rem; break-inside:avoid; }}
dt {{ font-weight: bold; }} dd {{ margin: 0 0 .65rem; }} a {{ color:#184c66; }} {page_break}
</style></head><body><header><p>{label}</p><h1>{title}</h1></header>
<p>{escape_lines(data['intro'])}</p>{''.join(sections)}<aside>{''.join(appendix)}</aside></body></html>"""


@router.get("/{aid_id}/export/{audience}")
def export(aid_id: AidId, audience: Literal["teacher", "student"], owner: Owner, db: DB,
           version: Annotated[int | None, Query(ge=1)] = None):
    aid = aid_required(db, owner, aid_id)
    if audience == "student" and aid.kind not in ("slides", "assignment", "activity", "rubric", "questionnaire", "experiment"):
        raise HTTPException(422, "这类材料只提供教师版。")
    saved = revision(db, aid, version)
    title = "".join(char for char in saved.data["title"] if char.isalnum() or char in "-_ ").strip()[:80] or "教学材料"
    name = quote(f"EduCraft-{title}-{audience}-v{saved.number}.html")
    return Response(render_html(aid, saved, audience == "student"), media_type="text/html", headers={
        "Content-Disposition": f'attachment; filename="EduCraft-aid.html"; filename*=UTF-8\'\'{name}',
    })
