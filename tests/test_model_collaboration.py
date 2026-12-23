"""Verify the request boundaries and optional Windows credential storage."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from educraft.credentials import forget_key, read_key, save_key
from educraft.db import make_engine, migrate
from educraft.knowledge import import_official
from educraft.models import Account, ModelReviewer, ModelSettings
from educraft.planning import ChainError, NewPlan, create_custom_plan, plan_version
from educraft.planning_api import SuggestionInput, suggestion
from educraft.planning_suggestions import draft_paths, grounded_reading, suggestion_context


class CollaborationTest(unittest.TestCase):
    def test_textbook_reading_rejects_fabricated_words_and_unstructured_plans(self):
        excerpt = "荷叶轻轻碰了碰。"
        data = {"原文词句": "碰了碰", "教材解读": "叠词使动作显得轻微。", "可能的误解": "可能忽视动作的轻重。", "追问": "如果改成撞击，声音会有什么不同？"}
        self.assertIn("「碰了碰」", grounded_reading(json.dumps(data), excerpt))
        with self.assertRaisesRegex(ChainError, "词句"):
            grounded_reading(json.dumps({**data, "原文词句": "撞了撞"}), excerpt)
        with self.assertRaisesRegex(ChainError, "重复"):
            grounded_reading(json.dumps({**data, "追问": excerpt}), excerpt)
        with self.assertRaisesRegex(ChainError, "教材解读"):
            grounded_reading("教学目标及课前准备", excerpt)

    def test_textbook_analysis_requires_edition_confirmation_and_local_material_permission(self):
        with TemporaryDirectory() as folder:
            engine = make_engine(Path(folder))
            try:
                migrate(engine)
                with Session(engine, expire_on_commit=False) as db:
                    db.add(Account(id=1, login_name="owner", display_name="教材核对", role="admin", password_hash="unused"))
                    db.flush()
                    db.add(ModelSettings(account_id=1, provider="ollama", model="fixture"))
                    db.commit()
                    plan = create_custom_plan(db, 1, NewPlan(title="解释诗句", subject="chinese", grade="四年级"))
                    key = plan.template_key
                    request = SuggestionInput(section="textbook_analysis", mode="model", include_local_context=True)
                    with patch("educraft.planning_api.model_suggestion", return_value="围绕已提供的短节选设计比较任务。") as model:
                        with self.assertRaisesRegex(HTTPException, "核对教材版本"):
                            suggestion(key, request, 1, db)
                        self.assertEqual(model.call_count, 0)
                        saved = plan_version(db, plan)
                        unconfirmed = suggestion_context(key, "goals", [], {**saved.data, "textbook": "未经核对的一版"}, True)
                        self.assertNotIn("实际教材", unconfirmed["teacher_material"])
                        saved.data = {**saved.data, "textbook": "测试教材 2026 版", "volume": "上册", "unit": "第二单元",
                                      "textbook_confirmed": True, "material_excerpt": "诗句证据的原创验收节选。"}
                        db.commit()
                        with self.assertRaisesRegex(HTTPException, "本机模型"):
                            suggestion(key, request.model_copy(update={"include_local_context": False}), 1, db)
                        with self.assertRaisesRegex(HTTPException, "其他窗口") as conflict:
                            suggestion(key, request.model_copy(update={"base_version": saved.number + 1}), 1, db)
                        self.assertEqual(conflict.exception.status_code, 409)
                        model.assert_not_called()
                        result = suggestion(key, request, 1, db)
                        self.assertEqual(result["origin"], "ai")
                        self.assertEqual(model.call_args.args[3]["teacher_material"]["实际教材"], "测试教材 2026 版")
            finally:
                engine.dispose()

    def test_generated_paths_validate_structure_and_class_minutes(self):
        step = {"name": "核对诗句", "teacher": "提供任务", "learner": "朗读和解释",
                "outcome": "有证据的口头解释", "risk": "提供句式支架", "minutes": 20}
        guided = {"title": "共同朗读", "reason": "从示范建立证据标准。", "activities": [step, {**step, "name": "独立解释"}]}
        inquiry = {"title": "小组证据卡", "reason": "从学生解释中发现理解困难。", "activities": [
            {**step, "name": "独立证据卡"}, {**step, "name": "互评证据卡"},
        ]}
        context = {"课时分钟数": 40}
        with patch("educraft.planning_suggestions.model_suggestion", side_effect=[json.dumps(guided), json.dumps(inquiry)] * 2) as model:
            paths = draft_paths("ollama", "fixture", "", context)
            self.assertEqual([path["title"] for path in paths], ["示范引导 · 共同朗读", "学生探究 · 小组证据卡"])
            self.assertNotEqual(model.call_args_list[0].args[3]["路径要求"], model.call_args_list[1].args[3]["路径要求"])
            adjusted = draft_paths("ollama", "fixture", "", {"课时分钟数": 35})
            self.assertTrue(all(path["schedule_adjusted"] for path in adjusted))
            self.assertTrue(all(sum(step["minutes"] for step in path["activities"]) == 35 for path in adjusted))
        with patch("educraft.planning_suggestions.model_suggestion", return_value="not a structured draft"):
            with self.assertRaisesRegex(ChainError, "可用的路径"):
                draft_paths("ollama", "fixture", "", context)

    def test_models_share_only_authorized_context_and_review_the_actual_draft(self):
        with TemporaryDirectory() as folder:
            engine = make_engine(Path(folder))
            try:
                migrate(engine)
                with Session(engine, expire_on_commit=False) as db:
                    db.add(Account(id=1, login_name="owner", display_name="协作测试", role="admin", password_hash="unused"))
                    db.flush()
                    db.add(ModelSettings(account_id=1, provider="ollama", model="draft-local"))
                    reviewer = ModelReviewer(account_id=1, provider="openai", model="review-cloud")
                    db.add(reviewer)
                    db.commit()
                    import_official(db)
                    plan = create_custom_plan(db, 1, NewPlan(title="私有测试标题", subject="math", grade="七年级"))
                    saved = plan_version(db, plan)
                    saved.data = {**saved.data, "material_excerpt": "有权使用的私有节选", "prior_knowledge": "测试 13800000000"}
                    db.commit()
                    with patch("educraft.planning_api.model_suggestion", side_effect=["AI 教案草稿", "查看适用年级"]) as model:
                        with self.assertRaises(HTTPException) as error:
                            suggestion(plan.template_key, SuggestionInput(section="goals", mode="collaborate",
                                                                         include_local_context=True), 1, db)
                        self.assertEqual(error.exception.status_code, 422)
                        with self.assertRaises(HTTPException):
                            suggestion(plan.template_key, SuggestionInput(section="goals", mode="collaborate",
                                                                         reviewer_key="test-only"), 1, db)
                        self.assertEqual(model.call_count, 0)
                        result = suggestion(plan.template_key, SuggestionInput(section="goals", mode="collaborate",
                                                                              reviewer_key="test-only", allow_cloud=True), 1, db)
                        self.assertEqual(result["review"], "查看适用年级")
                        self.assertNotIn("teacher_material", model.call_args_list[0].args[3])
                        self.assertEqual(model.call_args_list[1].args[4], "AI 教案草稿")
                    reviewer.provider = "ollama"
                    reviewer.model = "review-local"
                    db.commit()
                    with patch("educraft.planning_api.model_suggestion", side_effect=["新的草稿", "复核通过"]) as model:
                        result = suggestion(plan.template_key, SuggestionInput(section="goals", mode="collaborate",
                                                                              include_local_context=True), 1, db)
                        self.assertEqual(result["origin"], "ai")
                        private = model.call_args_list[0].args[3]["teacher_material"]
                        self.assertEqual(private["有权使用的必要节选"], "有权使用的私有节选")
                        self.assertNotIn("13800000000", private["班级已有知识"])
                        self.assertIn("〔省略标识〕", private["班级已有知识"])
            finally:
                engine.dispose()

    @unittest.skipUnless(os.name == "nt", "Windows credential vault is optional")
    def test_credentials_are_written_and_removed_from_windows_vault(self):
        target = f"EduCraft-test/{uuid4().hex}"
        try:
            save_key(target, "a-dummy-key-for-vault-test")
            self.assertEqual(read_key(target), "a-dummy-key-for-vault-test")
        except OSError as error:
            if getattr(error, "winerror", None) in (1312, 5):
                self.skipTest("This runner cannot use the signed-in Windows credential vault")
            raise
        else:
            forget_key(target)
            self.assertEqual(read_key(target), "")
        finally:
            try:
                forget_key(target)
            except OSError:
                pass
