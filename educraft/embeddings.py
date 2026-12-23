"""Opt-in semantic search using an installed loopback Ollama embedding model."""

from hashlib import sha256
from http.client import HTTPException as ProtocolError
import json
from math import isfinite, sqrt
import re
from threading import BoundedSemaphore
from time import monotonic
from typing import Annotated
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .api import DB, Owner
from .knowledge import find_passages, normalized
from .knowledge_models import EmbeddingSettings, KnowledgeVector
from .net import NoRedirect


router = APIRouter(prefix="/api/model-settings/embedding")
_workers = BoundedSemaphore(1)
MAX_ELIGIBLE = 400
MAX_NEW = 160
BATCH = 16
TAG_PATTERN = r"^(?:[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,119})?$"


class SemanticError(ValueError):
    pass


class EmbeddingInput(BaseModel):
    model: Annotated[str, StringConstraints(strip_whitespace=True, pattern=TAG_PATTERN)] = ""


@router.get("")
def embedding_settings(owner: Owner, db: DB):
    entry = db.get(EmbeddingSettings, owner)
    return {"model": entry.model if entry else ""}


@router.put("")
def set_embedding_settings(data: EmbeddingInput, owner: Owner, db: DB):
    if data.model:
        statement = insert(EmbeddingSettings).values(account_id=owner, model=data.model)
        db.execute(statement.on_conflict_do_update(index_elements=[EmbeddingSettings.account_id],
                                                   set_={"model": data.model}))
    else:
        db.execute(delete(EmbeddingSettings).where(EmbeddingSettings.account_id == owner))
    db.commit()
    return {"model": data.model}


def request_local(path: str, payload: dict | None, timeout: float):
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    request = Request(f"http://127.0.0.1:11434{path}", data=json.dumps(payload).encode() if payload else None, headers=headers)
    try:
        with build_opener(NoRedirect(), ProxyHandler({})).open(request, timeout=timeout) as response:
            body = response.read(4_000_001)
        if len(body) > 4_000_000:
            raise ValueError
        return json.loads(body)
    except HTTPError as error:
        with error:
            raise SemanticError("本地 Ollama 未能使用所选向量模型。请检查模型类型和名称。") from None
    except (OSError, ProtocolError, ValueError):
        raise SemanticError("本地 Ollama 未返回可用结果。请确认本地服务已启动，或使用关键词与相关概念。") from None


def installed_digest(model: str) -> str:
    try:
        models = request_local("/api/tags", None, timeout=5)["models"]
        for candidate in models:
            if (candidate["name"] in (model, f"{model}:latest") and re.fullmatch(r"[0-9a-f]{64}", candidate["digest"])
                    and candidate.get("size", 0) > 0 and not candidate["name"].endswith(":cloud")
                    and not candidate.get("remote_model") and not candidate.get("remote_host")):
                return candidate["digest"]
    except (KeyError, TypeError):
        raise SemanticError("本地服务返回了无法识别的模型清单。") from None
    raise SemanticError("本地模型列表中找不到所选向量模型。")


def normalized_vector(values: list) -> list[float]:
    if not isinstance(values, list) or not 1 <= len(values) <= 4096:
        raise ValueError("Unsupported embedding length")
    nums = [float(value) for value in values]
    length = sqrt(sum(value * value for value in nums))
    if not isfinite(length) or not length:
        raise ValueError("Invalid embedding")
    return [value / length for value in nums]


def embed(model: str, inputs: list[str], timeout: float) -> list[list[float]]:
    try:
        payload = request_local("/api/embed", {"model": model, "input": inputs, "truncate": True}, timeout)
        vectors = payload["embeddings"]
        if not isinstance(vectors, list) or len(vectors) != len(inputs):
            raise ValueError("Missing or extra embeddings")
        return [normalized_vector(item) for item in vectors]
    except (ValueError, KeyError, TypeError, OverflowError) as error:
        if isinstance(error, SemanticError):
            raise
        raise SemanticError("本地模型未返回可用于此批摘录的向量。") from None


def semantic_search(db: Session, owner: int, query: str, kind: str, subject: str, region: str,
                    stage: str, offset: int, policy_state: str = "", policy_ids: list[str] | None = None) -> tuple[list, bool]:
    settings = db.get(EmbeddingSettings, owner)
    if not settings:
        raise SemanticError("请先在模型设置填写本机 Ollama 的向量模型。")
    if not query.strip():
        raise SemanticError("请输入要查找的意思，例如「如何根据作品调整评价活动」。")
    matches, more = find_passages(db, "", "verified", kind, subject, region, stage, 0, page_size=MAX_ELIGIBLE,
                                  policy_state=policy_state, policy_ids=policy_ids)
    if more:
        raise SemanticError("此范围的资料较多。请选择类别、学科或地区来缩小语义检索范围。")
    if not matches:
        return [], False
    if not _workers.acquire(blocking=False):
        raise SemanticError("已有语义检索正在运行，请稍后再试。")
    try:
        return ranked(db, settings.model, query, matches, offset)
    finally:
        _workers.release()


def ranked(db: Session, model: str, query: str, matches: list, offset: int):
    digest = installed_digest(model)
    deadline = monotonic() + 35
    inputs = {passage.id: normalized(passage.search_text) for passage, _ in matches}
    fingerprints = {key: sha256(value.encode()).hexdigest() for key, value in inputs.items()}
    cached = db.scalars(select(KnowledgeVector).where(
        KnowledgeVector.model_digest == digest, KnowledgeVector.passage_id.in_(inputs),
    )).all()
    vectors = {record.passage_id: record.unit_vector for record in cached
               if record.source_hash == fingerprints[record.passage_id]}
    missing = [key for key in inputs if key not in vectors]
    if len(missing) > MAX_NEW:
        raise SemanticError("此范围首次需要索引较多摘录。请先按学科或地区缩小范围。")
    for start in range(0, len(missing), BATCH):
        keys = missing[start:start + BATCH]
        remaining = deadline - monotonic()
        if remaining < 1:
            raise SemanticError("首批向量索引尚未完成。已保存部分进度，可缩小范围或再次搜索。")
        new_vectors = embed(model, [inputs[key] for key in keys], min(12, remaining))
        values = [{"model_digest": digest, "passage_id": key, "source_hash": fingerprints[key], "unit_vector": vector}
                  for key, vector in zip(keys, new_vectors, strict=True)]
        statement = insert(KnowledgeVector)
        db.execute(statement.on_conflict_do_update(index_elements=["model_digest", "passage_id"], set_={
            "source_hash": statement.excluded.source_hash, "unit_vector": statement.excluded.unit_vector,
        }), values)
        db.commit()
        vectors.update(zip(keys, new_vectors, strict=True))
    query_vector = embed(model, [normalized(query)], 8)[0]
    if any(len(values) != len(query_vector) for values in vectors.values()):
        raise SemanticError("模型返回的向量维度不同，无法比较当前摘录。")
    scores = {key: sum(a * b for a, b in zip(vector, query_vector, strict=True)) for key, vector in vectors.items()}
    ordered = sorted(matches, key=lambda pair: (-scores[pair[0].id], pair[0].id))
    return ordered[offset:offset + 20], len(ordered) > offset + 20
