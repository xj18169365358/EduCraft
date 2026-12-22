"""Authenticated storage and download of teacher-owned original documents."""

from hashlib import sha256
from pathlib import PurePath
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import StringConstraints
from sqlalchemy import func, literal, select
from sqlalchemy.dialects.sqlite import insert
from starlette.concurrency import run_in_threadpool

from .api import DB, Owner
from .knowledge import now
from .material_models import PrivateMaterial
from .materials import MAX_UPLOAD, SUPPORTED, parse_material


router = APIRouter(prefix="/api/materials")
MaterialId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
MAX_LIBRARY_BYTES = 128 * 1024 * 1024


def record_view(record: PrivateMaterial, *, include_excerpt: bool = False):
    summary = {field: getattr(record, field) for field in ("id", "name", "kind", "size", "purpose", "created_at")}
    if include_excerpt:
        summary["excerpt"] = record.excerpt
    return summary


def find_material(db: DB, owner: Owner, material_id: MaterialId) -> PrivateMaterial:
    record = db.get(PrivateMaterial, material_id)
    if not record or record.account_id != owner:
        raise HTTPException(404, "找不到这份私有资料。")
    return record


@router.get("")
def list_materials(owner: Owner, db: DB):
    items = db.scalars(select(PrivateMaterial).where(PrivateMaterial.account_id == owner)
                      .order_by(PrivateMaterial.created_at.desc(), PrivateMaterial.id))
    return {"items": [record_view(item) for item in items], "max_file_bytes": MAX_UPLOAD,
            "max_library_bytes": MAX_LIBRARY_BYTES}


@router.post("", status_code=201)
async def add_material(request: Request, owner: Owner, db: DB,
                       name: Annotated[str, Query(min_length=1, max_length=180)],
                       purpose: Annotated[str, Query(min_length=1, max_length=300)],
                       rights: bool = False):
    name = name.strip()
    kind = PurePath(name).suffix.lower()
    if kind not in SUPPORTED:
        raise HTTPException(415, "请选择 TXT、DOCX 或 PDF 资料。")
    if any(char in name for char in "/\\:") or not name.isprintable() or not purpose.strip():
        raise HTTPException(422, "请填写有效文件名和来源或使用说明。")
    if not rights:
        raise HTTPException(422, "请确认有权保存资料，并移除学生个人信息。")
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_UPLOAD:
            raise HTTPException(413, "每份资料的大小不能超过 6 MB。")
        content.extend(chunk)
    if not content:
        raise HTTPException(422, "请选择可读取的资料文件。")
    raw = bytes(content)
    digest = sha256(raw).hexdigest()
    existing = select(PrivateMaterial).where(PrivateMaterial.account_id == owner, PrivateMaterial.sha256 == digest)
    if item := db.scalar(existing):
        return record_view(item, include_excerpt=True)
    parsed = await run_in_threadpool(parse_material, kind, raw, allow_empty=True)
    if "error" in parsed:
        raise HTTPException(422, parsed["error"])
    fields = {"id": uuid4().hex, "account_id": owner, "name": name, "kind": kind, "sha256": digest,
              "size": len(raw), "purpose": purpose.strip(), "excerpt": parsed["text"],
              "created_at": now(), "content": raw}
    total = select(func.coalesce(func.sum(PrivateMaterial.size), 0)).where(PrivateMaterial.account_id == owner).scalar_subquery()
    within_limit = select(*(literal(value) for value in fields.values())).where(total + len(raw) <= MAX_LIBRARY_BYTES)
    statement = insert(PrivateMaterial).from_select(list(fields), within_limit).on_conflict_do_nothing(
        index_elements=["account_id", "sha256"],
    )
    db.execute(statement)
    record = db.scalar(existing)
    if not record:
        raise HTTPException(413, "私有资料库已接近 128 MB。请移除不用的资料再上传。")
    db.commit()
    return record_view(record, include_excerpt=True)


@router.get("/{material_id}")
def read_material(material_id: MaterialId, owner: Owner, db: DB):
    return record_view(find_material(db, owner, material_id), include_excerpt=True)


@router.get("/{material_id}/download")
def download_material(material_id: MaterialId, owner: Owner, db: DB):
    record = find_material(db, owner, material_id)
    name = quote(record.name, safe="")
    return Response(record.content, media_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="EduCraft-material{record.kind}"; filename*=UTF-8\'\'{name}',
    })


@router.delete("/{material_id}", status_code=204)
def remove_material(material_id: MaterialId, owner: Owner, db: DB):
    db.delete(find_material(db, owner, material_id))
    db.commit()
    return Response(status_code=204)
