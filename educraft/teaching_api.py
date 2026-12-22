from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

from .api import DB, Owner
from .teaching import ChainError, UpdateChain, create_example, evidence_options, existing_case, revision, save_chain, view_chain
from .teaching_export import evidence_html


router = APIRouter(prefix="/api/teaching")


@router.get("/example")
def example(owner: Owner, db: DB):
    case = existing_case(db, owner)
    return view_chain(db, case, revision(db, case)) if case else None


@router.post("/example", status_code=201)
def load_example(owner: Owner, db: DB):
    try:
        case = create_example(db, owner)
        return view_chain(db, case, revision(db, case))
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None


@router.get("/evidence-options")
def options(_owner: Owner, db: DB):
    return evidence_options(db)


@router.put("/example")
def save_example(data: UpdateChain, owner: Owner, db: DB):
    case = existing_case(db, owner)
    if not case:
        raise HTTPException(404, "请先载入示例课。")
    try:
        return view_chain(db, case, save_chain(db, case, data))
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None


@router.get("/example/export", response_class=HTMLResponse)
def export_example(owner: Owner, db: DB, version: Annotated[int | None, Query(ge=1)] = None):
    case = existing_case(db, owner)
    if not case:
        raise HTTPException(404, "请先保存依据链。")
    try:
        chain = view_chain(db, case, revision(db, case, version))
    except ChainError as error:
        raise HTTPException(error.status, str(error)) from None
    number = chain["version"]
    filename = quote(f"EduCraft-夏日绝句-依据链-v{number}.html")
    return HTMLResponse(evidence_html(chain), headers={
        "Content-Disposition": f'attachment; filename="EduCraft-evidence-v{number}.html"; filename*=UTF-8\'\'{filename}',
    })
