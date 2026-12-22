import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sqlalchemy import select
from sqlalchemy.orm import Session

from educraft.backup import copy_database
from educraft.db import make_engine, migrate
from educraft.knowledge import SourceProbe, import_official, latest_checks
from educraft.knowledge_models import KnowledgeDocument, KnowledgeMonitor, KnowledgePassage
from educraft.models import Account, LoginSession
from educraft.monitor import run_due, schedule_apply
from educraft.planning import create_plan


class MaintenanceTest(unittest.TestCase):
    def test_monitor_marks_changes_without_promoting_or_replacing_excerpts(self):
        with TemporaryDirectory() as folder:
            engine = make_engine(Path(folder))
            try:
                migrate(engine)
                with Session(engine) as db:
                    import_official(db)
                    doc = db.get(KnowledgeDocument, "chinese-2022")
                    source = db.scalar(select(KnowledgePassage).where(KnowledgePassage.document_id == doc.id))
                    baseline = source.body, source.review_status, doc.sha256
                    scheduled = schedule_apply(db, doc, 168)
                    scheduled.next_check = "2000-01-01T00:00:00+00:00"
                    db.commit()
                    source_id = source.id
                self.assertTrue(run_due(engine, lambda _: SourceProbe("changed", "test changed", "1" * 64)))
                with Session(engine) as db:
                    doc = db.get(KnowledgeDocument, "chinese-2022")
                    source = db.get(KnowledgePassage, source_id)
                    check = latest_checks(db, {doc.id})[doc.id]
                    self.assertEqual(check.observed_sha256, "1" * 64)
                    self.assertEqual((source.body, source.review_status, doc.sha256), baseline)
                    db.get(KnowledgeMonitor, doc.id).next_check = "2000-01-01T00:00:00+00:00"
                    db.commit()
                self.assertTrue(run_due(engine, lambda _: SourceProbe("unavailable", "test disconnected")))
                self.assertFalse(run_due(engine, lambda _: self.fail("The check should be deferred")))
                with Session(engine) as db:
                    self.assertEqual(latest_checks(db, {"chinese-2022"})["chinese-2022"].status, "unavailable")
                    self.assertEqual(latest_checks(db, {"chinese-2022"}, successful_only=True)["chinese-2022"].status, "changed")
            finally:
                engine.dispose()

    def test_backup_retains_work_without_carrying_sessions_or_overwriting(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            engine = make_engine(root)
            try:
                migrate(engine)
                with Session(engine) as db:
                    db.add(Account(id=1, display_name="备份测试", password_hash="unused-test-hash"))
                    db.flush()
                    db.add(LoginSession(token_hash="x" * 64, account_id=1, expires_at=1234))
                    db.commit()
                    import_official(db)
                    create_plan(db, 1, "linear-equation")
                source = root / "educraft.sqlite3"
                backup = root / "backup.sqlite3"
                restored = root / "restored" / "educraft.sqlite3"
                copy_database(source, backup)
                copy_database(backup, restored)
                for file, sessions in ((source, 1), (backup, 0), (restored, 0)):
                    db = sqlite3.connect(file)
                    try:
                        self.assertEqual(db.execute("select count(*) from lesson_plans").fetchone(), (1,))
                        self.assertEqual(db.execute("select count(*) from knowledge_passages").fetchone(), (30,))
                        self.assertEqual(db.execute("select count(*) from login_sessions").fetchone(), (sessions,))
                    finally:
                        db.close()
                with self.assertRaises(FileExistsError):
                    copy_database(backup, restored)
            finally:
                engine.dispose()
