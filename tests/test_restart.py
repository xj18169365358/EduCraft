"""Exercise the real local API across two separate server processes."""

from contextlib import contextmanager
from http.cookiejar import CookieJar
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic, sleep
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener
from uuid import uuid4
from unittest.mock import patch
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]


class LocalWorkshopTest(unittest.TestCase):
    def setUp(self):
        self.browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"

    def request(self, path, method="GET", data=None, headers=None):
        payload = json.dumps(data).encode() if data is not None else None
        request = Request(self.base + "/api" + path, data=payload, method=method, headers=headers or {})
        if payload is not None:
            request.add_header("Content-Type", "application/json")
        try:
            response = self.browser.open(request, timeout=2)
        except HTTPError as error:
            response = error
        with response:
            body = response.read()
            return response.status, json.loads(body) if body else None

    @contextmanager
    def running(self, data_dir):
        with TemporaryFile() as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "educraft.server", "--port", str(self.port), "--data-dir", data_dir],
                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                deadline = monotonic() + 15
                while monotonic() < deadline and process.poll() is None:
                    try:
                        if self.request("/health")[0] == 200:
                            break
                    except (URLError, TimeoutError):
                        sleep(0.1)
                else:
                    log.seek(0)
                    self.fail(f"EduCraft did not start: {log.read().decode(errors='replace')}")
                yield
            finally:
                if process.poll() is None:
                    if os.name == "nt":
                        # The Windows venv executable delegates to another Python process.
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                       capture_output=True, check=True)
                    else:
                        process.terminate()
                process.wait(timeout=8)

    def test_repeat_launch_opens_only_the_default_workbench(self):
        from scripts import start

        with TemporaryDirectory(prefix="educraft-launch-") as folder:
            workspace = Path(folder) / "EduCraft"
            with patch.dict(os.environ, LOCALAPPDATA=folder), self.running(str(workspace)), patch.object(
                start.webbrowser, "open", return_value=True,
            ) as launch, patch.object(sys, "argv", ["start.py", "--port", str(self.port)]):
                self.assertTrue(start.workbench_ready(self.port, default_only=True))
                self.assertEqual(start.main(), 0)
                launch.assert_called_once_with(self.base)
                with patch.object(sys, "argv", [*sys.argv, "--no-browser"]), self.assertRaises(RuntimeError):
                    start.main()
                launch.assert_called_once()
            with self.running(folder):
                self.assertTrue(start.workbench_ready(self.port))
                self.assertFalse(start.workbench_ready(self.port, default_only=True))

    def test_source_and_settings_survive_restart(self):
        path = f"/sources/{uuid4()}"
        source = {
            "name": "义务教育课程方案和课程标准（2022 年版）",
            "organization": "教育部",
            "kind": "curriculum",
            "url": "https://www.gov.cn/zhengce/zhengceku/2022-04/21/content_5686535.htm",
            "notes": "教材〔2022〕2号",
        }
        password = {"password": "temporary-local-test-password"}
        settings = {"provider": "ollama", "model": "test-local-model"}

        with TemporaryDirectory(prefix="educraft-smoke-") as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request("/sources")[0], 401)
                self.assertEqual(self.request("/account/setup", "POST", {**password, "display_name": "测试老师"})[0], 201)
                self.assertEqual(self.request("/sources"), (200, []))
                self.assertEqual(self.request(path, "PUT", source, {"Origin": "https://example.org"})[0], 403)
                self.assertEqual(self.request(path, "PUT", {**source, "url": "file:///private.txt"})[0], 422)
                self.assertEqual(self.request("/sources"), (200, []))
                status, first = self.request(path, "PUT", source, {"Origin": self.base})
                self.assertEqual(status, 201)
                self.assertEqual(first["review_status"], "pending")
                self.assertEqual(self.request(path, "PUT", source), (200, first))
                self.assertEqual(self.request(path, "PUT", {**source, "notes": "另一份备注"})[0], 409)
                self.assertEqual(self.request("/model-settings", "PUT", settings), (200, settings))

            self.assertTrue((Path(data_dir) / "educraft.sqlite3").is_file())
            with self.running(data_dir):
                self.assertEqual(self.request("/sources"), (200, [first]))
                self.assertEqual(self.request(path), (200, first))
                self.assertEqual(self.request("/model-settings"), (200, settings))
                self.assertEqual(self.request("/account/logout", "POST"), (204, None))
                self.assertEqual(self.request(path)[0], 401)
                self.assertEqual(self.request("/account/login", "POST", password)[0], 200)
                self.assertEqual(self.request(path), (200, first))

    def test_official_search_and_pending_review_survive_restart(self):
        from urllib.parse import quote, unquote

        document = "/knowledge/documents/chinese-2022"
        local_excerpt = {
            "section": "三、课程目标／第二学段／阅读与鉴赏第4项",
            "body": "诵读优秀诗文，注意在诵读过程中体验情感，展开想象，领悟诗文大意。",
            "stage": "primary", "pdf_page": 17, "print_page": "10",
        }
        with TemporaryDirectory(prefix="educraft-knowledge-") as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request("/knowledge")[0], 401)
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": "temporary-catalog-test-password", "display_name": "校对测试",
                })[0], 201)
                self.assertEqual(self.request("/knowledge")[1]["counts"]["documents"], 0)
                _, imported = self.request("/knowledge/import-official", "POST")
                self.assertEqual(imported["counts"], {"documents": 8, "verified": 30, "pending": 0})
                _, repeated = self.request("/knowledge/import-official", "POST")
                self.assertEqual(repeated["passages_added"], 0)

                search = f"/knowledge/search?q={quote('诵读')}&subject=chinese"
                original = self.request(search)[1]["results"]
                self.assertEqual(len(original), 1)
                self.assertTrue(original[0]["original_url"].endswith("#page=17"))
                self.assertEqual(original[0]["print_page"], "10")
                policy = self.request(f"/knowledge/search?q={quote('作业 总量')}&kind=policy")[1]["results"][0]
                self.assertIn("第5项", policy["section"])
                period = "/knowledge/search?kind=policy&published_from=2022-04-21&published_to=2022-04-21"
                same_day = self.request(period)[1]["results"]
                self.assertEqual({r["document"]["id"] for r in same_day}, {"course-notice-2022"})
                self.assertEqual(self.request(period + "&region=beijing")[1]["results"], [])
                related = self.request("/knowledge/search?method=related&published_to=2021-07-24&q=" + quote("作业时长"))
                self.assertEqual({r["document"]["id"] for r in related[1]["results"]}, {"double-reduction-2021"})
                self.assertEqual(self.request("/knowledge/search?published_from=2022-04-22&published_to=2022-04-21")[0], 422)
                self.assertEqual(self.request("/knowledge/search?published_to=2022-02-30")[0], 422)
                self.assertTrue(unquote(policy["original_url"]).endswith("#UCAP-CONTENT:~:text=分类明确作业总量。"))
                self.assertEqual(self.request(document + "/passages", "POST", {**local_excerpt, "pdf_page": 110})[0], 422)

                status, pending = self.request(document + "/passages", "POST", local_excerpt)
                self.assertEqual(status, 201)
                self.assertEqual(pending["review_status"], "pending")
                self.assertEqual(self.request(search)[1]["results"], original)
                self.assertEqual(self.request(search + "&status=pending")[1]["results"][0]["id"], pending["id"])

            with self.running(data_dir):
                self.assertEqual(self.request(search)[1]["results"], original)
                self.assertEqual(self.request(search + "&status=pending")[1]["results"][0]["id"], pending["id"])
                verify = f"/knowledge/passages/{pending['id']}/verify"
                self.assertEqual(self.request(verify, "POST", {"compared_with_original": False})[0], 422)
                status, reviewed = self.request(verify, "POST", {"compared_with_original": True})
                self.assertEqual(status, 200)
                self.assertEqual(reviewed["reviewed_by"], "校对测试")
                self.assertEqual(len(self.request(search)[1]["results"]), 2)

    def test_teaching_chain_saves_reopens_and_exports_versioned_evidence(self):
        path = "/teaching/example"
        with TemporaryDirectory(prefix="educraft-teaching-") as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request(path)[0], 401)
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": "temporary-teaching-test-password", "display_name": "课例测试",
                })[0], 201)
                self.assertEqual(self.request(path, "POST")[0], 409)
                self.assertEqual(self.request("/knowledge/import-official", "POST")[0], 200)
                status, first = self.request(path, "POST")
                self.assertEqual(status, 201)
                self.assertEqual(first["title"], "《夏日绝句》")
                self.assertEqual(first["nodes"]["assessment"]["depends_on"], ["goal", "activity"])
                self.assertEqual([link["passage"]["pdf_page"] for link in first["nodes"]["goal"]["links"]], [16, 17])
                self.assertTrue(any("真实学情" in gap for gap in first["nodes"]["activity"]["gaps"]))
                self.assertTrue(all(node["links"] for node in first["nodes"].values()))

                changed_text = "独立诵读后，用一处词句说明自己的理解。<课堂记录>"
                data = {"base_version": first["version"], "nodes": {
                    key: {"content": changed_text if key == "activity" else node["content"], "links": [
                        {"passage_id": link["passage"]["id"], "reason": link["reason"]} for link in node["links"]
                    ]} for key, node in first["nodes"].items()
                }}
                status, edited = self.request(path, "PUT", data)
                self.assertEqual(status, 200)
                self.assertEqual(edited["version"], 2)
                self.assertEqual(edited["nodes"]["activity"]["links"][0]["status"], "needs_review")
                self.assertEqual(edited["nodes"]["goal"]["links"][0]["status"], "verified")
                self.assertEqual(self.request(path, "PUT", data)[0], 409)
                self.assertEqual(self.request(path, "POST")[1]["version"], 2)

            with self.running(data_dir):
                self.assertEqual(self.request(path), (200, edited))
                with self.browser.open(self.base + "/api" + path + "/export?version=2", timeout=2) as export:
                    html = export.read().decode("utf-8")
                    self.assertIn("attachment", export.headers["Content-Disposition"])
                    self.assertIn("#page=17", html)
                    self.assertIn("印刷页 10", html)
                    self.assertIn("关联待复核", html)
                    self.assertIn("&lt;课堂记录&gt;", html)
                with self.browser.open(self.base + "/api" + path + "/export?version=1", timeout=2) as export:
                    html = export.read().decode("utf-8")
                    self.assertIn("保存版本 1", html)
                    self.assertNotIn("课堂记录", html)

                data["base_version"] = 2
                data["nodes"]["activity"]["confirm_alignment"] = True
                status, reviewed = self.request(path, "PUT", data)
                self.assertEqual(status, 200)
                self.assertEqual(reviewed["version"], 3)
                self.assertEqual(reviewed["nodes"]["activity"]["links"][0]["status"], "verified")

    def test_planning_modes_versions_upload_and_exports(self):
        from pypdf import PdfReader
        from educraft.planning_export import pdf_font

        math = "/planning/linear-equation"
        chinese = "/planning/summer-quatrain"
        with TemporaryDirectory(prefix="educraft-plan-test-") as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request("/planning")[0], 401)
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": "temporary-planning-test-password", "display_name": "备课回归",
                })[0], 201)
                self.assertEqual(self.request(math, "POST")[0], 409)
                self.assertEqual(self.request("/knowledge/import-official", "POST")[0], 200)
                self.assertEqual(self.request(chinese, "POST")[1]["evidence"]["chain_version"], 1)
                self.assertEqual(self.request("/planning/neighborhood-map", "POST")[0], 409)
                self.assertEqual(self.request("/knowledge/import-official?pack=expanded", "POST")[1]["passages_added"], 3)
                self.assertEqual(self.request("/knowledge/import-official?pack=expanded", "POST")[1]["passages_added"], 0)
                self.assertEqual(self.request("/knowledge/search?subject=geography")[1]["results"][0]["pdf_page"], 11)
                self.assertEqual(self.request("/planning/neighborhood-map", "POST")[1]["evidence"]["references"][0]["passage"]["pdf_page"], 11)
                for key, pages in (("directions", {11, 59}), ("paper-bridge", {12})):
                    code, sample = self.request("/planning/" + key, "POST")
                    self.assertEqual(code, 201)
                    self.assertEqual({item["passage"]["pdf_page"] for item in sample["evidence"]["references"]}, pages)
                    self.assertTrue(sample["evidence"]["gaps"])
                status, start = self.request(math, "POST")
                self.assertEqual(status, 201)
                self.assertEqual({item["passage"]["pdf_page"] for item in start["evidence"]["references"]}, {63})
                self.assertEqual(len(start["quality"]), 9)
                self.assertEqual(next(item for item in start["quality"] if item["dimension"] == "依据完整性")["result"], "缺项")
                self.assertEqual(len(start["data"]["alignments"]), 3)
                self.assertEqual([check["references"] for check in start["evidence"]["goal_checks"]], [[0], [1], [2]])
                self.assertTrue(all(not check["warnings"] for check in start["evidence"]["goal_checks"]))
                _, reference = self.request(math + "/suggestions", "POST", {"section": "goals"})
                self.assertEqual(reference["label"], "离线备课参考")
                self.assertEqual(self.request(math + "/suggestions", "POST", {"section": "goals", "mode": "model"})[0], 422)
                self.assertEqual(self.request("/model-settings", "PUT", {"provider": "openai", "model": "test"})[0], 200)
                self.assertEqual(self.request(math + "/suggestions", "POST", {"section": "goals", "mode": "model"})[0], 422)

                upload = Request(self.base + "/api" + math + "/material?name=fixture.txt", data="本地节选。".encode(), method="POST")
                with self.browser.open(upload, timeout=10) as response:
                    self.assertEqual(json.load(response)["text"], "本地节选。")
                new = self.request(math + "/paths/balance")[1]
                data = {**start["data"], "pathway": new["id"], "activities": new["activities"], "duration": 42}
                status, saved = self.request(math, "PUT", {"base_version": 1, "data": data})
                self.assertEqual(status, 200)
                self.assertEqual(saved["version"], 2)
                self.assertEqual(next(item for item in saved["quality"] if item["dimension"] == "实际可实施性")["result"], "缺项")
                self.assertIn("找不到对应活动", saved["evidence"]["goal_checks"][0]["warnings"][0])
                self.assertEqual(next(item for item in saved["quality"] if item["dimension"] == "评价一致性")["result"], "缺项")
                self.assertEqual(self.request(math, "PUT", {"base_version": 1, "data": data})[0], 409)

            with self.running(data_dir):
                self.assertEqual(self.request(math), (200, saved))
                self.assertEqual([row["version"] for row in self.request(math + "/versions")[1]], [2, 1])
                self.assertEqual(self.request(math + "?version=1")[1]["data"]["pathway"], "context")
                with self.browser.open(self.base + "/api" + math + "/export/docx?version=1", timeout=8) as response:
                    with ZipFile(BytesIO(response.read())) as document:
                        self.assertIn(b"#page=63", document.read("word/_rels/document.xml.rels"))
                        self.assertIn("保存版本 1".encode(), document.read("word/document.xml"))
                        self.assertEqual(document.read("word/document.xml").count("目标依据".encode()), 3)
                try:
                    pdf_font()
                except ValueError:
                    return  # The PDF font is a documented host dependency.
                with self.browser.open(self.base + "/api" + math + "/export/pdf", timeout=8) as response:
                    reader = PdfReader(BytesIO(response.read()))
                    self.assertIn("保存版本 2", "\n".join(page.extract_text() for page in reader.pages))
                    self.assertTrue(any(page.get("/Annots") for page in reader.pages))

    def test_each_starter_path_keeps_its_goals_tied_to_activities_and_sources(self):
        pages = {
            "summer-quatrain": [[16], [17]], "linear-equation": [[63], [63], [63]],
            "directions": [[11], [11, 59]], "paper-bridge": [[12], [12]],
            "neighborhood-map": [[11], [11, 11]],
        }
        with TemporaryDirectory(prefix="educraft-goals-") as folder, self.running(folder):
            self.request("/account/setup", "POST", {"password": "goal-test-local", "display_name": "逐项核对"})
            self.request("/knowledge/import-official", "POST")
            self.request("/knowledge/import-official?pack=expanded", "POST")
            for key, expected in pages.items():
                url = "/planning/" + key
                status, plan = self.request(url, "POST")
                self.assertEqual(status, 201)
                self.assertEqual(len(plan["paths"]), 2)
                for path in plan["paths"]:
                    with self.subTest(key=key, path=path):
                        preview = self.request(url + "/paths/" + path)[1]
                        data = {**plan["data"], "pathway": path, "activities": preview["activities"],
                                "alignments": preview["alignments"]}
                        code, plan = self.request(url, "PUT", {"base_version": plan["version"], "data": data})
                        self.assertEqual(code, 200)
                        checks = plan["evidence"]["goal_checks"]
                        refs = plan["evidence"]["references"]
                        self.assertEqual([[refs[i]["passage"]["pdf_page"] for i in row["references"]] for row in checks], expected)
                        self.assertTrue(all(not row["warnings"] for row in checks))
                        if key == "linear-equation":
                            self.assertEqual([refs[c["references"][0]]["passage"]["section"][-2] for c in checks], ["1", "2", "8"])
                        with self.browser.open(self.base + "/api" + url + "/export/html", timeout=5) as response:
                            html = response.read().decode("utf-8").split("</ol>")[0]
                        for row in plan["data"]["alignments"]:
                            self.assertIn(row["activity"], html)
                            self.assertIn(row["criterion"], html)
                        self.assertEqual(html.count("目标依据"), sum(map(len, expected)))
                old_data = {**plan["data"], "alignments": [{"activity": data["activities"][0]["name"]}]}
                code, old = self.request(url, "PUT", {"base_version": plan["version"], "data": old_data})
                self.assertEqual(code, 200)
                self.assertIn("该目标暂无直接原文依据。", old["evidence"]["goal_checks"][0]["warnings"])
                self.assertEqual(old["data"]["alignments"][0]["passage_ids"], [])
                self.assertIsNone(old["goal_example"])
                without = {**plan["data"], "alignments": []}
                code, example = self.request(url, "PUT", {"base_version": old["version"], "data": without})
                self.assertEqual(code, 200)
                self.assertEqual(example["goal_example"]["rows"], preview["alignments"])
                self.assertEqual(example["goal_example"]["checks"], checks)
                self.assertFalse(example["evidence"]["goal_checks"])
                self.assertEqual(self.request(url)[1], example)
                with self.browser.open(self.base + "/api" + url + "/export/html", timeout=5) as response:
                    markup = response.read().decode("utf-8")
                self.assertNotIn("目标依据", markup)
                self.assertIn("待补充对应关系", markup)

    def test_member_permissions_and_private_lessons(self):
        with TemporaryDirectory(prefix="educraft-members-") as data_dir:
            with self.running(data_dir):
                identity = "temporary-admin-members-password"
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": identity, "display_name": "管理测试",
                })[1]["role"], "admin")
                self.assertEqual(self.request("/knowledge/import-official", "POST")[0], 200)
                self.assertEqual(self.request("/planning/summer-quatrain", "POST")[0], 201)
                admin = self.browser
                members = {}
                for role in ("teacher", "reviewer"):
                    password = f"temporary-{role}-member-password"
                    status, member = self.request("/members", "POST", {
                        "login_name": role, "display_name": role, "role": role, "password": password,
                    })
                    self.assertEqual(status, 201)
                    self.assertEqual(self.request("/members", "POST", {
                        "login_name": role, "display_name": role, "role": role, "password": password,
                    })[0], 409)
                    self.browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
                    self.assertEqual(self.request("/account/login", "POST", {
                        "login_name": role, "password": password,
                    })[1]["role"], role)
                    self.assertEqual(self.request("/members")[0], 403)
                    self.assertEqual(self.request("/planning/summer-quatrain")[0], 404)
                    members[role] = (member, self.browser)
                    self.browser = admin
                _, self.browser = members["teacher"]
                self.assertEqual(self.request("/account")[1]["display_name"], "teacher")
                self.assertEqual(self.request("/knowledge/import-official", "POST")[0], 403)
                status, pending = self.request("/knowledge/documents/chinese-2022/passages", "POST", {
                    "section": "第17页待核验测试", "body": "本地权限回归短句。", "stage": "primary", "pdf_page": 17,
                })
                self.assertEqual(status, 201)
                mark = f"/knowledge/passages/{pending['id']}/verify"
                self.assertEqual(self.request(mark, "POST", {"compared_with_original": True})[0], 403)
                _, self.browser = members["reviewer"]
                self.assertEqual(self.request(mark, "POST", {"compared_with_original": True})[1]["reviewed_by"], "reviewer")
                member, self.browser = members["teacher"]
                teacher = self.browser
                self.browser = admin
                self.assertEqual(self.request(f"/members/{member['id']}", "PUT", {"enabled": False})[0], 200)
                self.browser = teacher
                self.assertEqual(self.request("/planning")[0], 401)

    def test_shared_copy_needs_separate_review_and_omits_teacher_notes(self):
        with TemporaryDirectory(prefix="educraft-sharing-") as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": "temporary-sharing-admin-password", "display_name": "审核管理",
                })[0], 201)
                clients = {"admin": self.browser}
                for name in ("submitter", "reader"):
                    password = "temporary-sharing-" + name
                    self.browser = clients["admin"]
                    self.assertEqual(self.request("/members", "POST", {
                        "login_name": name, "display_name": name, "password": password,
                    })[0], 201)
                    self.browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
                    self.assertEqual(self.request("/account/login", "POST", {"login_name": name, "password": password})[0], 200)
                    clients[name] = self.browser
                self.browser = clients["submitter"]
                status, aid = self.request("/aids", "POST", {"kind": "activity", "title": "模拟换图活动"})
                self.assertEqual(status, 201)
                path = "/aids/" + aid["id"]
                status, saved = self.request(path, "PUT", {"base_version": 1, "title": aid["title"], "rows": [
                    {"title": "同伴任务", "body": "公开的教学活动", "notes": "只留在私人原稿里的标记"},
                ]})
                self.assertEqual(status, 200)
                request = {"aid_id": aid["id"], "version": saved["version"], "category": "case",
                           "origin": "ai_simulation", "purpose": "模拟情境交流", "permission": "作者授权工作区内使用"}
                self.assertEqual(self.request("/community", "POST", request)[0], 422)
                status, item = self.request("/community", "POST", {**request, "confirmed": True})
                self.assertEqual(status, 201)
                self.assertEqual(item["status"], "pending")
                share = "/community/" + item["id"]
                review = {"approve": True, "note": "已对照共享副本和许可。"}
                self.assertEqual(self.request(share + "/review", "POST", review)[0], 403)
                self.browser = clients["reader"]
                self.assertEqual(self.request("/community")[1], [])
                self.assertEqual(self.request(share)[0], 404)
                self.assertEqual(self.request(path)[0], 404)
                self.browser = clients["admin"]
                self.assertEqual(self.request(share + "/review", "POST", review)[1]["status"], "published")
                self.browser = clients["reader"]
                self.assertEqual(self.request("/community")[1][0]["origin"], "ai_simulation")
                self.assertNotIn("events", self.request(share)[1])
                with self.browser.open(self.base + "/api" + share + "/download", timeout=8) as response:
                    html = response.read().decode("utf-8")
                self.assertIn("公开的教学活动", html)
                self.assertNotIn("只留在私人原稿里的标记", html)
                self.browser = clients["submitter"]
                self.assertEqual(self.request(share + "/withdraw", "POST")[1]["status"], "withdrawn")
                self.browser = clients["reader"]
                self.assertEqual(self.request(share)[0], 404)

    def test_catalog_provenance_metadata_only_and_excerpt_review(self):
        from urllib.parse import urlencode

        base = "/knowledge/catalog"
        with TemporaryDirectory(prefix="educraft-catalog-") as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request(base)[0], 401)
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": "temporary-catalog-fixture-password", "display_name": "书目回归",
                })[0], 201)
                self.assertEqual(self.request(base + "/import-references", "POST")[1]["added"], 3)
                self.assertEqual(self.request(base + "/import-references", "POST")[1]["added"], 0)
                self.assertEqual(self.request(base + "/import-cases", "POST"), (200, {"added": 4}))
                self.assertEqual(self.request(base + "/import-cases", "POST"), (200, {"added": 0}))
                matches = self.request(base + "?" + urlencode({"q": "毛细效应 刘洋", "kind": "case"}))[1]["documents"]
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0]["source_profile"]["reported_date"], "2022-10-12")
                self.assertEqual(matches[0]["source_profile"]["origin"], "official")
                self.assertFalse(matches[0]["source_profile"]["excerpt_permission"])
                self.assertTrue(matches[0]["url"].endswith("t20221013_51024.html"))
                self.assertEqual(self.request("/knowledge/search?kind=case")[1]["results"], [])
                doi = "10.1080/0969595980050102"
                _, bibliography = self.request(base + "?" + urlencode({"q": doi, "kind": "research"}))
                self.assertEqual(bibliography["documents"][0]["source_profile"]["identifier"], doi)
                self.assertEqual(self.request("/knowledge/search?kind=research")[1]["results"], [])
                passage = {"section": "本地测试", "body": "合规测试节选", "stage": "primary"}
                case = "/knowledge/documents/" + matches[0]["id"]
                self.assertEqual(self.request(case + "/passages", "POST", passage)[0], 422)
                report_reference = "/knowledge/documents/" + bibliography["documents"][0]["id"]
                self.assertEqual(self.request(report_reference + "/passages", "POST", passage)[0], 422)
                candidate = {"kind": "textbook", "origin": "publisher", "title": "测试教材",
                             "organization": "回归测试出版社", "edition": "测试版", "url": "https://example.org/textbook",
                             "stage": "primary", "grade": "三年级", "subject": "chinese", "volume": "上册",
                             "use_note": "测试用虚构材料", "excerpt_permission": True}
                status, record = self.request(base, "POST", candidate)
                self.assertEqual(status, 201)
                document_id = record["id"]
                path = "/knowledge/documents/" + document_id
                self.assertEqual(record["source_profile"]["metadata_status"], "pending")
                self.assertEqual(self.request(path + "/passages", "POST", passage)[0], 422)
                self.assertEqual(self.request(base + "/" + document_id + "/review", "POST", {
                    "compared_with_source": True, "note": "本地回归检查。",
                })[1]["source_profile"]["metadata_status"], "verified")
                self.assertEqual(self.request(path + "/passages", "POST", {**passage, "stage": "all"})[0], 422)
                status, excerpt = self.request(path + "/passages", "POST", passage)
                self.assertEqual(status, 201)
                self.assertEqual(excerpt["review_status"], "pending")
                self.assertEqual(self.request("/knowledge/search?kind=textbook")[1]["results"], [])
                verified = self.request(f"/knowledge/passages/{excerpt['id']}/verify", "POST", {"compared_with_original": True})
                self.assertEqual(verified[1]["review_status"], "verified")
                new_version = {**candidate, "edition": "后续测试版", "replaces": document_id}
                self.assertEqual(self.request(base, "POST", new_version)[1]["source_profile"]["replaces"], document_id)
                self.assertEqual(self.request(path + "/monitor", "PUT", {"hours": 24})[0], 422)
            with self.running(data_dir):
                _, response = self.request("/knowledge/search?kind=textbook")
                self.assertEqual(response["results"][0]["document"]["edition"], candidate["edition"])

    def test_teaching_aids_versions_privacy_and_export(self):
        with TemporaryDirectory(prefix="educraft-aids-") as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request("/aids")[0], 401)
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": "temporary-teaching-aid-password", "display_name": "工具回归",
                })[0], 201)
                _, library = self.request("/aids")
                self.assertEqual(len(library["catalog"]), 10)
                self.assertEqual(self.request("/knowledge/import-official", "POST")[0], 200)
                self.assertEqual(self.request("/planning/linear-equation", "POST")[0], 201)
                for kind in library["catalog"]:
                    status, material = self.request("/aids", "POST", {
                        "kind": kind, "title": f"入门工具 {kind}", "lesson": "linear-equation",
                    })
                    self.assertEqual(status, 201, kind)
                    self.assertEqual(material["lesson"]["version"], 1)
                    path = "/aids/" + material["id"]
                    self.assertEqual(self.request(path, "PUT", {"title": material["title"], "rows": material["rows"],
                                                                "base_version": 1})[1]["version"], 1, kind)
                    if kind == "assignment":
                        assignment = path
                        status, saved = self.request(path, "PUT", {
                            "base_version": 1, "title": "分层练习", "rows": [
                                {"title": "基础", "body": "<script>课堂题目</script>", "answers": "教师答案保留", "time": "5"},
                            ],
                        })
                        self.assertEqual(status, 200)
                        self.assertEqual(saved["version"], 2)
                        self.assertEqual(self.request(path, "PUT", {"base_version": 1, "title": "旧", "rows": []})[0], 409)
                        self.assertEqual(self.request(path + "?version=1", "DELETE")[0], 409)
                    if kind == "resource":
                        self.assertEqual(self.request(path, "PUT", {"base_version": 1, "title": "安全检查",
                                                                    "rows": [{"url": "javascript:alert(1)"}]})[0], 422)
            with self.running(data_dir):
                self.assertEqual(self.request(assignment)[1]["version"], 2)
                self.assertEqual([item["version"] for item in self.request(assignment + "/versions")[1]], [2, 1])
                for audience in ("student", "teacher"):
                    with self.browser.open(self.base + "/api" + assignment + "/export/" + audience, timeout=8) as response:
                        html = response.read().decode("utf-8")
                    self.assertIn("&lt;script&gt;课堂题目&lt;/script&gt;", html)
                    self.assertEqual("教师答案保留" in html, audience == "teacher")
                    self.assertEqual("#page=63" in html, audience == "teacher")
                self.assertEqual(self.request(assignment + "?version=2", "DELETE")[0], 204)
                self.assertEqual(self.request(assignment + "?version=1")[0], 404)

    def test_custom_plan_persists_matching_evidence_and_gaps(self):
        from urllib.parse import urlencode

        path = "/planning"
        with TemporaryDirectory(prefix="educraft-custom-plan-") as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request(path, "POST", {"title": "比例", "subject": "math", "grade": "八年级"})[0], 401)
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": "temporary-custom-plan-password", "display_name": "自建教案回归",
                })[0], 201)
                self.assertEqual(self.request(path, "POST", {"title": "比例", "subject": "math", "grade": "高中"})[0], 422)
                status, first = self.request(path, "POST", {"title": "用方程解决购物问题", "subject": "math", "grade": "七年级"})
                self.assertEqual(status, 201)
                self.assertTrue(first["custom"])
                self.assertEqual(len(first["evidence"]["gaps"]), 5)
                lesson = path + "/" + first["key"]
                self.assertEqual(self.request("/knowledge/import-official", "POST")[0], 200)
                query = urlencode({"q": "一元一次方程", "subject": "math", "stage": "middle"})
                passage = self.request(f"/knowledge/search?{query}")[1]["results"][0]
                data = {**first["data"], "learning_experience": "能从价签中整理两种数量。", "citations": [
                    {"passage_id": passage["id"], "use": "goals", "reason": "用等量关系理解列方程的步骤。"},
                ], "school_system": "six-three", "activities": [{"name": "比较价签"}],
                    "alignments": [{"goal": "说明等量关系", "activity": "比较价签",
                                    "task": "提交一张价签说明", "criterion": "指出两种数量及等量关系",
                                    "passage_ids": [passage["id"]]}]}
                self.assertEqual(self.request(lesson, "PUT", {"base_version": 1, "data": {**data, "subject": "english"}})[0], 422)
                self.assertEqual(self.request(lesson, "PUT", {
                    "base_version": 1, "data": {**data, "citations": [data["citations"][0]] * 2},
                })[0], 422)
                status, stored = self.request(lesson, "PUT", {"base_version": 1, "data": data})
                self.assertEqual(status, 200)
                self.assertEqual(stored["version"], 2)
                self.assertEqual(stored["evidence"]["references"][0]["passage"]["pdf_page"], 63)
                self.assertEqual(stored["evidence"]["goal_checks"], [{"references": [0], "warnings": []}])
                self.assertEqual(len(stored["evidence"]["gaps"]), 3)
                self.assertEqual(len(stored["evidence"]["layers"]), 8)
                self.assertEqual(next(item for item in stored["evidence"]["layers"] if item["label"] == "教育理论")["status"], "缺少可用依据")
                self.assertEqual(self.request(lesson, "PUT", {"base_version": 1, "data": data})[0], 409)
                self.assertEqual(self.request(lesson, "PUT", {"base_version": 2, "data": data})[1]["version"], 2)
                self.assertEqual(self.request(lesson + "/suggestions", "POST", {"section": "goals"})[0], 200)
                source = "/knowledge/documents/" + passage["document"]["id"]
                trust_path = source + "/trust-review"
                trust = {"classification": "disputed", "note": "回归测试暂停引用。", "basis_url": passage["document"]["url"]}
                self.assertEqual(self.request(trust_path, "POST", trust)[0], 201)
                self.assertEqual(self.request(lesson)[1]["evidence"]["references"][0]["status"], "needs_review")
                self.assertTrue(self.request(lesson)[1]["evidence"]["goal_checks"][0]["warnings"])
                self.assertEqual(self.request(f"/knowledge/search?{query}")[1]["results"], [])
                self.assertEqual(self.request(trust_path, "POST", {**trust, "classification": "accepted"})[0], 201)
                stored = self.request(lesson)[1]
            with self.running(data_dir):
                self.assertEqual(self.request(lesson), (200, stored))
                self.assertEqual(self.request(lesson + "?version=1")[1]["data"]["citations"], [])
                with self.browser.open(self.base + "/api" + lesson + "/export/docx", timeout=8) as response:
                    with ZipFile(BytesIO(response.read())) as document:
                        self.assertIn(b"#page=63", document.read("word/_rels/document.xml.rels"))
                        self.assertIn("用等量关系理解".encode(), document.read("word/document.xml"))
                with self.browser.open(self.base + "/api" + lesson + "/export/html", timeout=8) as response:
                    html = response.read().decode("utf-8")
                self.assertIn("#page=63", html)
                self.assertIn("指出两种数量及等量关系", html)
                self.assertIn("目标依据", html)
                goal_detail = html.split("</ol>", 1)[0]
                self.assertIn("用等量关系理解列方程的步骤。", goal_detail)
                self.assertIn("印刷页 56", goal_detail)
                self.assertIn(stored["evidence"]["references"][0]["passage"]["body"], goal_detail)
                broken_row = {**data["alignments"][0], "passage_ids": [8000000]}
                broken = {**data, "activities": data["activities"] * 2, "alignments": [broken_row],
                          "questions": "仅供测试的模型问题", "suggestion_origins": {"questions": "ai"}}
                code, changed = self.request(lesson, "PUT", {"base_version": 2, "data": broken})
                self.assertEqual(code, 200)
                check = changed["evidence"]["goal_checks"][0]
                self.assertFalse(check["references"])
                self.assertTrue(any("重名" in item for item in check["warnings"]))
                self.assertTrue(any("不在本教案" in item for item in check["warnings"]))
                with self.browser.open(self.base + "/api" + lesson + "/export/html", timeout=8) as response:
                    markup = response.read().decode("utf-8")
                    self.assertIn("AI 设计建议，尚无直接来源支持", markup)
                    self.assertIn("该目标暂无直接原文依据", markup)
                self.assertEqual(self.request(lesson + "?version=2")[1], {**stored, "current_version": 3})
                self.assertEqual(self.request(lesson + "?version=1", "DELETE")[0], 409)
                self.assertEqual(self.request(lesson + "?version=3", "DELETE")[0], 204)
                self.assertEqual(self.request(lesson + "?version=1")[0], 404)

    def test_quality_excerpts_match_subject_grade_and_original_pages(self):
        from urllib.parse import urlencode

        with TemporaryDirectory(prefix="educraft-quality-") as folder, self.running(folder):
            self.request("/account/setup", "POST", {"password": "test-quality-catalog", "display_name": "核对课标"})
            self.request("/knowledge/import-official", "POST")
            path = "/knowledge/import-official?pack=quality"
            status, imported = self.request(path, "POST")
            self.assertEqual(status, 200)
            self.assertEqual((imported["documents_added"], imported["passages_added"]), (0, 12))
            self.assertEqual(imported["counts"]["verified"], 42)
            self.assertEqual(self.request(path, "POST")[1]["passages_added"], 0)
            expected = {"chinese": ([46], [53, 54]), "math": ([90, 90], [96]),
                        "english": ([51, 51], [59, 60]), "science": ([121, 122], [127])}
            for subject, groups in expected.items():
                for term, pages in zip(("学业质量描述", "评价建议"), groups):
                    query = urlencode({"subject": subject, "q": term})
                    rows = self.request("/knowledge/search?" + query)[1]["results"]
                    self.assertEqual(sorted(row["pdf_page"] for row in rows), pages, subject)
                    for row in rows:
                        self.assertEqual(int(row["print_page"]) + 7, row["pdf_page"])
                        self.assertTrue(row["original_url"].endswith("#page=" + str(row["pdf_page"])))
                        prior = subject == "english" and row["pdf_page"] == 59
                        self.assertEqual(row["reviewed_at"], "2026-12-14" if prior else "2026-12-23")
            query = urlencode({"subject": "science", "q": "控制变量的方法"})
            item = self.request("/knowledge/search?" + query)[1]["results"][0]
            self.assertEqual(item["grades"], ["三年级", "四年级"])
            path = "/planning/paper-bridge"
            plan = self.request(path, "POST")[1]
            data = {**plan["data"], "grade": "五年级", "citations": [
                {"passage_id": item["id"], "use": "assessment", "reason": "核对控制变量的实验设计。"}]}
            self.assertEqual(self.request(path, "PUT", {"base_version": 1, "data": data})[0], 422)
            data["grade"] = "四年级"
            self.assertEqual(self.request(path, "PUT", {"base_version": 1, "data": data})[0], 200)
            data["grade"] = "六年级"
            self.assertEqual(self.request(path, "PUT", {"base_version": 2, "data": data})[0], 422)

    def test_edited_goal_requires_review_of_the_saved_version(self):
        from copy import deepcopy

        url = "/planning/summer-quatrain"
        with TemporaryDirectory(prefix="educraft-goal-review-") as folder, self.running(folder):
            self.request("/account/setup", "POST", {"password": "test-lesson-review", "display_name": "教学核对"})
            self.request("/knowledge/import-official", "POST")
            start = self.request(url, "POST")[1]
            data = deepcopy(start["data"])
            data["alignments"][1]["criterion"] = "引用原句解释读法，允许不同理解。"
            result = self.request(url, "PUT", {"base_version": 1, "data": data})[1]
            self.assertEqual(result["evidence"]["pending_goals"], [1])
            self.assertEqual(result["evidence"]["goal_checks"][0]["warnings"], [])
            with self.browser.open(self.base + "/api" + url + "/export/html", timeout=8) as response:
                self.assertIn("原文已核验，目标关联待复核", response.read().decode())
            data["resources"] = "朗读卡"
            self.assertEqual(self.request(url, "PUT", {"base_version": 2, "data": data, "confirm_goal": 1})[0], 409)
            result = self.request(url, "PUT", {"base_version": 2, "data": data})[1]
            self.assertEqual(result["evidence"]["pending_goals"], [1])
            self.assertEqual(self.request(url, "PUT", {"base_version": 2, "data": data, "confirm_goal": 1})[0], 409)
            self.assertEqual(self.request(url, "PUT", {"base_version": 3, "data": data, "confirm_goal": 0})[0], 409)
            status, confirmed = self.request(url, "PUT", {"base_version": 3, "data": data, "confirm_goal": 1})
            self.assertEqual(status, 200)
            self.assertEqual(confirmed["version"], 4)
            self.assertEqual(confirmed["evidence"]["goal_reviews"]["1"]["version"], 4)
            with self.browser.open(self.base + "/api" + url + "/export/html", timeout=8) as response:
                self.assertIn("目标关联复核记录　版本 4", response.read().decode())
            self.assertEqual(confirmed["evidence"]["goal_checks"], start["evidence"]["goal_checks"])
            self.assertEqual(self.request(url + "?version=3")[1]["evidence"]["pending_goals"], [1])
            data["activities"][-1]["name"] = "调整后的活动"
            changed = self.request(url, "PUT", {"base_version": 4, "data": data})[1]
            self.assertEqual(changed["evidence"]["pending_goals"], [1])
            self.assertNotIn("goal_reviews", changed["evidence"])
            self.assertEqual(self.request(url, "PUT", {"base_version": 5, "data": data, "confirm_goal": 1})[0], 422)

    def test_starter_keeps_teacher_sources_separate_from_template_refresh(self):
        from urllib.parse import urlencode

        url = "/planning/summer-quatrain"
        with TemporaryDirectory(prefix="educraft-supplement-") as folder:
            with self.running(folder):
                self.request("/account/setup", "POST", {"password": "temporary-supplement", "display_name": "试用"})
                for path in ("import-official", "catalog/import-references", "import-research"):
                    self.assertEqual(self.request("/knowledge/" + path, "POST")[0], 200)
                plan = self.request(url, "POST")[1]
                self.assertEqual(plan["subject_id"], "chinese")
                original = plan["evidence"]["references"]
                query = urlencode({"q": "反馈的信息内容", "kind": "research", "stage": "primary"})
                paper = self.request("/knowledge/search?" + query)[1]["results"][0]
                book = "reference-renjiao-chinese-four-upper"
                citation = {"passage_id": paper["id"], "use": "research", "reason": "核对反馈中给出的具体信息。"}
                data = {**plan["data"], "textbook_ref": book, "citations": [citation]}
                for bad in ({"grade": "三年级"}, {"subject": "math"},
                            {"textbook": "回归样例", "volume": "下册", "unit": "测试单元", "textbook_confirmed": True},
                            {"citations": [{**citation, "passage_id": original[0]["passage"]["id"], "use": "goals"}]}):
                    self.assertEqual(self.request(url, "PUT", {"base_version": 1, "data": {**data, **bad}})[0], 422)
                status, updated = self.request(url, "PUT", {"base_version": 1, "data": data})
                self.assertEqual(status, 200)
                self.assertEqual(updated["evidence"]["textbook"]["id"], book)
                self.assertEqual(updated["evidence"]["references"][:-1], original)
                extra = updated["evidence"]["references"][-1]
                self.assertTrue(extra["supplement"])
                self.assertFalse(extra["public_quote"])
                self.assertEqual(updated["evidence"]["goal_checks"], plan["evidence"]["goal_checks"])
                refreshed = self.request(url, "PUT", {"base_version": 2, "refresh_evidence": True, "data": data})[1]
                self.assertEqual(refreshed, updated)
                self.assertEqual(self.request(url + "?version=1")[1]["evidence"], plan["evidence"])
            with self.running(folder):
                self.assertEqual(self.request(url)[1], updated)
                with self.browser.open(self.base + "/api" + url + "/export/html", timeout=8) as response:
                    html = response.read().decode("utf-8")
                for value in ("#page=17", "CC BY 4.0", "版次待核对", "人民教育出版社", citation["reason"]):
                    self.assertIn(value, html)
                status, removed = self.request(url, "PUT", {"base_version": 2, "data": plan["data"]})
                self.assertEqual(status, 200)
                self.assertNotIn("textbook", removed["evidence"])
                self.assertEqual(removed["evidence"]["references"], original)
                self.assertEqual(self.request(url + "?version=2")[1]["evidence"], updated["evidence"])

    def test_research_is_linkable_and_exports_page_and_license(self):
        from urllib.parse import urlencode

        with TemporaryDirectory(prefix="educraft-research-") as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": "temporary-research-password", "display_name": "研究引用验收",
                })[0], 201)
                status, summary = self.request("/knowledge/import-research", "POST")
                self.assertEqual((status, summary["documents_added"], summary["passages_added"]), (200, 1, 2))
                self.assertEqual(self.request("/knowledge/import-research", "POST")[1]["passages_added"], 0)
                query = urlencode({"q": "反馈的信息内容", "kind": "research", "stage": "primary"})
                passage = self.request(f"/knowledge/search?{query}")[1]["results"][0]
                self.assertEqual(passage["reviewed_by"], "出版方论文原页校对")
                self.assertTrue(passage["original_url"].endswith("/pdf#page=1"))
                _, plan = self.request("/planning", "POST", {"title": "用诗句说明理解", "subject": "chinese", "grade": "四年级"})
                lesson = "/planning/" + plan["key"]
                data = {**plan["data"], "citations": [{"passage_id": passage["id"], "use": "research",
                        "reason": "评价卡提供学生可采取的下一步行动，反馈后复核学生修改。"}]}
                status, saved = self.request(lesson, "PUT", {"base_version": 1, "data": data})
                self.assertEqual(status, 200)
                self.assertFalse(saved["evidence"]["references"][0]["public_quote"])
                theory = next(layer for layer in saved["evidence"]["layers"] if layer["label"] == "教育理论")
                self.assertEqual(theory["status"], "有原文关联")
                with self.browser.open(self.base + "/api" + lesson + "/export/html", timeout=8) as response:
                    html = response.read().decode("utf-8")
                self.assertIn("/pdf#page=1", html)
                self.assertIn("https://creativecommons.org/licenses/by/4.0/", html)
                self.assertIn("原文关联已核对", html)
                with self.browser.open(self.base + "/api" + lesson + "/export/docx", timeout=8) as response:
                    with ZipFile(BytesIO(response.read())) as document:
                        self.assertIn(b"CC BY 4.0", document.read("word/document.xml"))
                        self.assertIn(b"/pdf#page=1", document.read("word/_rels/document.xml.rels"))

    def test_private_original_survives_restart_and_respects_owner(self):
        from urllib.parse import urlencode

        payload = "用于授权测试的课文节选。".encode()
        with TemporaryDirectory() as data_dir:
            with self.running(data_dir):
                self.assertEqual(self.request("/account/setup", "POST", {
                    "password": "temporary-files-owner-password", "display_name": "测例",
                })[0], 201)
                _, plan = self.request("/planning", "POST", {"title": "私有文件测例", "subject": "chinese", "grade": "四年级"})
                lesson = f"/planning/{plan['key']}"
                params = urlencode({"name": "演练资料.txt", "purpose": "回归测试", "rights": "true"})
                upload_url = self.base + "/api/materials?" + params
                with self.browser.open(Request(upload_url, payload, method="POST"), timeout=8) as response:
                    stored = json.load(response)
                with self.browser.open(Request(upload_url, payload, method="POST"), timeout=8) as response:
                    self.assertEqual(json.load(response)["id"], stored["id"])
                self.assertEqual(stored["excerpt"], payload.decode())
                material = f"/materials/{stored['id']}"
                self.assertEqual(self.request("/materials")[1]["items"][0]["size"], len(payload))
                self.assertEqual(self.request("/members", "POST", {
                    "login_name": "another", "display_name": "第二账号", "role": "teacher",
                    "password": "temporary-files-second-password",
                })[0], 201)
                owner_browser = self.browser
                self.browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
                self.assertEqual(self.request("/account/login", "POST", {
                    "login_name": "another", "password": "temporary-files-second-password",
                })[0], 200)
                self.assertEqual(self.request(material)[0], 404)
                self.assertEqual(self.request(material, "DELETE")[0], 404)
                _, other_plan = self.request("/planning", "POST", {"title": "第二账号教案", "subject": "chinese", "grade": "四年级"})
                other_data = {**other_plan["data"], "material_file": stored["id"]}
                self.assertEqual(self.request(f"/planning/{other_plan['key']}", "PUT", {"base_version": 1, "data": other_data})[0], 422)
                self.browser = owner_browser
                linked = {**plan["data"], "material_file": stored["id"], "material_excerpt": stored["excerpt"]}
                self.assertEqual(self.request(lesson, "PUT", {"base_version": 1, "data": linked})[1]["evidence"]["material_original"]["available"], True)
            with self.running(data_dir):
                with self.browser.open(self.base + "/api" + material + "/download", timeout=8) as response:
                    self.assertEqual(response.read(), payload)
                    self.assertTrue(response.headers["Content-Disposition"].startswith("attachment;"))
                self.assertEqual(self.request(material, "DELETE")[0], 204)
                self.assertEqual(self.request(material)[0], 404)
                record = self.request(lesson)[1]
                self.assertEqual(record["data"]["material_excerpt"], payload.decode())
                self.assertFalse(record["evidence"]["material_original"]["available"])


if __name__ == "__main__":
    unittest.main()
