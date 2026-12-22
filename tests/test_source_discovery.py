"""Exercise announcement discovery and the audited path to default retrieval."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from educraft.db import make_engine, migrate
from educraft.feed_api import CandidateReview, FeedInput, approve_candidate, check_feed, create_feed, obtain_candidate
from educraft.feed_models import FeedCandidate
from educraft.feeds import FeedError, Obtained, discover_items
from educraft.knowledge import find_passages
from educraft.knowledge_api import PassageInput, ReviewInput, import_passage, verify_passage
from educraft.knowledge_catalog import ReviewProfile, SourceProfile, create, review
from educraft.models import Account


BASE = "https://www.gov.cn/fixture-educraft.htm"
FIXTURE = "https://www.gov.cn/fixture-educraft-revision.pdf"


class SourceDiscoveryTest(unittest.TestCase):
    def test_parsers_limit_candidates_to_safe_official_addresses(self):
        html = '<a href="/fixture-educraft-revision.pdf"><span>课程标准</span> 修订</a><a href="https://example.org/c.htm">课程标准</a>'
        self.assertEqual(discover_items(BASE, "html", "课程标准", html.encode(), "utf-8"), {FIXTURE: "课程标准 修订"})
        rss = f'<rss><channel><item><title>公布修订</title><link>{FIXTURE}</link></item></channel></rss>'
        self.assertEqual(discover_items(BASE, "rss", "", rss.encode(), "utf-8"), {FIXTURE: "公布修订"})
        data = f'{{"items":[{{"title":"公布修订","url":"{FIXTURE}"}}]}}'
        self.assertEqual(discover_items(BASE, "api", "修订", data.encode(), "utf-8"), {FIXTURE: "公布修订"})
        with self.assertRaises(FeedError):
            discover_items(BASE, "rss", "", b"<!DOCTYPE document><rss/>", "utf-8")

    def test_verified_passage_is_searchable_after_candidate_approval(self):
        with TemporaryDirectory() as folder:
            engine = make_engine(Path(folder))
            try:
                migrate(engine)
                with Session(engine, expire_on_commit=False) as db:
                    db.add(Account(id=1, login_name="owner", display_name="候选审核测试", role="admin", password_hash="unused"))
                    db.commit()
                    feed = create_feed(FeedInput(title="测试公告", url=BASE, keyword="课标"), 1, db)
                    listing = f'<a href="{FIXTURE}">测试课标修订</a>'.encode()
                    with patch("educraft.feeds.fetch", return_value=(listing, "utf-8")):
                        self.assertEqual(check_feed(feed["id"], 1, db)["status"], "checked")
                        self.assertEqual(check_feed(feed["id"], 1, db)["status"], "checked")
                    item = db.scalars(select(FeedCandidate)).one()
                    self.assertEqual(item.status, "detected")
                    with patch("educraft.feed_api.fetch", return_value=Obtained("d" * 64, "pdf")):
                        self.assertEqual(obtain_candidate(item.id, 1, db)["status"], "downloaded")
                    record = create(SourceProfile(kind="curriculum", origin="official", title="测试课标",
                                                  organization="测试发布机构", edition="测试版", url=FIXTURE, file_format="pdf",
                                                  page_count=4, use_note="测试节选", excerpt_permission=True,
                                                  candidate_id=item.id), 1, db)
                    doc_id = record["id"]
                    self.assertEqual(item.status, "pending")
                    with self.assertRaises(HTTPException):
                        approve_candidate(item.id, CandidateReview(confirmed=True, note="测试审核"), 1, db)
                    review(doc_id, ReviewProfile(compared_with_source=True, note="校对版本"), 1, db)
                    passage = import_passage(doc_id, PassageInput(section="测试条款", body="测试学习任务", pdf_page=2), 1, db)
                    verify_passage(passage["id"], ReviewInput(compared_with_original=True), 1, db)
                    self.assertEqual(find_passages(db, "测试学习", "verified", "curriculum", "", "", "", 0)[0], [])
                    self.assertEqual(approve_candidate(item.id, CandidateReview(confirmed=True, note="版本和节选核验通过"), 1, db)["approved_by"], "候选审核测试")
                    rows = find_passages(db, "测试学习", "verified", "curriculum", "", "", "", 0)[0]
                    self.assertEqual(rows[0][0].pdf_page, 2)
            finally:
                engine.dispose()
