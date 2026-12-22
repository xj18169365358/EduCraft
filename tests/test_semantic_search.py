"""Verify the local retrieval index without requiring a downloaded Ollama model."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.orm import Session

from educraft.db import make_engine, migrate
from educraft.embeddings import SemanticError, installed_digest, semantic_search
from educraft.knowledge import find_related, import_official
from educraft.knowledge_models import EmbeddingSettings, KnowledgeVector
from educraft.models import Account


class SemanticSearchTest(unittest.TestCase):
    def test_related_concepts_find_reviewed_sources(self):
        with TemporaryDirectory() as folder, Session(engine := make_engine(Path(folder))) as db:
            try:
                migrate(engine)
                import_official(db)
                (rows, _more), terms = find_related(db, "用诗句支持观点", "verified", "curriculum", "chinese", "", "primary", 0)
                self.assertIn("诗文大意", terms)
                self.assertTrue(any(passage.pdf_page == 17 for passage, _doc in rows))
                self.assertTrue(all(passage.review_status == "verified" for passage, _doc in rows))
            finally:
                db.close()
                engine.dispose()

    def test_embedding_cache_reuses_vectors_and_checks_model_digest(self):
        def fake_vectors(_model, inputs, _timeout):
            return [[1.0, 0.0] if "一元一次方程" in text or text == "等号两边一起减" else [0.0, 1.0]
                    for text in inputs]

        with TemporaryDirectory() as folder, Session(engine := make_engine(Path(folder))) as db:
            try:
                migrate(engine)
                import_official(db)
                db.add(Account(id=1, login_name="owner", display_name="检索测试", role="admin", password_hash="unused"))
                db.flush()
                db.add(EmbeddingSettings(account_id=1, model="fixture:latest"))
                db.commit()
                with patch("educraft.embeddings.installed_digest", return_value="a" * 64), patch(
                    "educraft.embeddings.embed", side_effect=fake_vectors,
                ) as model:
                    rows, _ = semantic_search(db, 1, "等号两边一起减", "curriculum", "math", "", "middle", 0)
                    self.assertEqual(rows[0][0].pdf_page, 63)
                    self.assertEqual(model.call_count, 2)
                    semantic_search(db, 1, "等号两边一起减", "curriculum", "math", "", "middle", 0)
                    self.assertEqual(model.call_count, 3)
                    self.assertGreater(len(db.scalars(select(KnowledgeVector)).all()), 1)
                with patch("educraft.embeddings.request_local", return_value={"models": [
                    {"name": "fixture:latest", "digest": "a" * 64, "size": 0, "remote_host": "https://remote.example"},
                ]}):
                    with self.assertRaises(SemanticError):
                        installed_digest("fixture:latest")
            finally:
                db.close()
                engine.dispose()
