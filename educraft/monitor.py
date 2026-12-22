import asyncio
from datetime import UTC, datetime, timedelta
import logging

from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .knowledge import SourceProbe, check_original, now
from .knowledge_models import KnowledgeCheck, KnowledgeDocument, KnowledgeMonitor


logger = logging.getLogger(__name__)


def in_hours(hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat(timespec="seconds")


def schedule_apply(db: Session, doc: KnowledgeDocument, hours: int) -> KnowledgeMonitor | None:
    previous = db.get(KnowledgeMonitor, doc.id)
    if not hours:
        if previous:
            db.delete(previous)
            db.commit()
        return None
    if previous and previous.interval_hours == hours:
        return previous
    data = {"interval_hours": hours, "next_check": in_hours(hours)}
    statement = insert(KnowledgeMonitor).values(document_id=doc.id, **data)
    db.execute(statement.on_conflict_do_update(index_elements=[KnowledgeMonitor.document_id], set_=data))
    db.commit()
    if previous:
        db.refresh(previous)
    return db.get(KnowledgeMonitor, doc.id)


def store_check(db: Session, doc_id: str, probe: SourceProbe) -> KnowledgeCheck:
    check = KnowledgeCheck(document_id=doc_id, checked_at=now(), **probe._asdict())
    db.add(check)
    return check


def run_due(engine, fetch=check_original) -> bool:
    """Claim one check so duplicate local instances do not run the same request."""
    with Session(engine, expire_on_commit=False) as db:
        current = now()
        waiting = db.scalar(select(KnowledgeMonitor).where(KnowledgeMonitor.next_check <= current)
                            .order_by(KnowledgeMonitor.next_check).limit(1))
        if not waiting:
            return False
        doc_id, period = waiting.document_id, waiting.interval_hours
        lease = in_hours(0.25)
        claimed = db.execute(update(KnowledgeMonitor).where(
            KnowledgeMonitor.document_id == doc_id, KnowledgeMonitor.next_check == waiting.next_check,
        ).values(next_check=lease)).rowcount
        if not claimed:
            return False
        document = db.get(KnowledgeDocument, doc_id)
        db.commit()
    probe = fetch(document)
    with Session(engine) as db:
        store_check(db, doc_id, probe)
        db.execute(update(KnowledgeMonitor).where(KnowledgeMonitor.document_id == doc_id, KnowledgeMonitor.next_check == lease)
                   .values(next_check=in_hours(min(period, 6) if probe.status == "unavailable" else period)))
        db.commit()
    return True


async def monitor_forever(engine, stop: asyncio.Event, run_feed=None) -> None:
    while not stop.is_set():
        try:
            did_document = await asyncio.to_thread(run_due, engine)
            did_feed = await asyncio.to_thread(run_feed, engine) if run_feed and not stop.is_set() else False
            interval = 3 if did_document or did_feed else 30
        except Exception:
            logger.exception("Official source monitor could not complete a check")
            interval = 60
        try:
            await asyncio.wait_for(stop.wait(), interval)
        except TimeoutError:
            continue
