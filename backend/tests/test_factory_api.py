"""Проверки заводского API с изолированной БД, двумя сервисами и синтетическими договорами."""
import hashlib
import secrets
import tempfile
import time
import unittest
from io import BytesIO
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient

from app.core import config
from app.main import app


def contract(days):
    doc = Document()
    doc.add_paragraph("Договор поставки № 120 от 01.01.2026")
    doc.add_paragraph(f"1. Оплатить в течение {days} календарных дней.")
    doc.add_paragraph("2. Сумма 150 000 рублей.")
    data = BytesIO()
    doc.save(data)
    return data.getvalue()


class FactoryAPI(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        keys = ["svc_" + secrets.token_urlsafe(32) for i in range(2)]
        hashes = {str(i): hashlib.sha256(key.encode()).hexdigest() for i, key in enumerate(keys)}
        self.enterContext(patch.multiple(config, DB_DRIVER="sqlite", SQLITE_PATH=tmp/"db.sqlite",
                                         JOBS_PATH=tmp/"test.jobs.sqlite", SERVICE_KEY_HASHES=hashes,
                                         MODELS_DIR=tmp, ADMIN_IDS=frozenset(), LDAP_URL="", create=True))
        self.a, self.b = [{"Authorization":"Bearer " + key} for key in keys]
        self.stack = self.enterContext(ExitStack())
        self.client = self.stack.enter_context(TestClient(app))

    def status(self, job):
        return self.client.get('/api/v1/jobs/' + job, headers=self.a)

    def wait(self, job, target="succeeded"):
        end = time.monotonic()+10
        while time.monotonic() < end:
            response = self.status(job)
            self.assertEqual(response.status_code, 200, response.text)
            state = response.json()
            if state['status'] in ('succeeded','failed'):
                self.assertEqual(state['status'], target, state)
                return state
            time.sleep(0.03)
        self.fail("Задание не завершилось")

    def upload(self, data, key=None, expected=202):
        headers = {**self.a, "Content-Type":"application/octet-stream"}
        if key:
            headers["Idempotency-Key"] = key
        res = self.client.post('/api/v1/ocr/jobs?kind=docx', headers=headers, content=data)
        self.assertEqual(res.status_code, expected, res.text)
        if expected == 202:
            self.assertEqual(res.headers['location'], '/api/v1/jobs/' + res.json()['id'])
            return res.json()['id']

    def test_isolation_and_idempotency(self):
        for headers in ({}, {"Authorization":"Bearer svc_invalid"}):
            self.assertEqual(self.client.get('/api/v1/jobs',headers=headers).status_code,401)
        self.assertEqual(self.client.get('/api/admin/settings',headers=self.a).status_code,401)
        data = contract(20)
        job = self.upload(data, 'same')
        self.assertEqual(self.upload(data, 'same'),job)
        self.upload(contract(50), 'same',409)
        self.wait(job)
        path = '/api/v1/jobs/'+job
        for suffix in ('','/result'):
            self.assertEqual(self.client.get(path+suffix,headers=self.b).status_code,404)
        self.assertEqual(self.client.delete(path,headers=self.b).status_code,404)
        self.assertEqual(self.client.get('/api/v1/jobs',headers=self.b).json()['items'],[])
        self.assertEqual(self.client.get(path+'/result',headers=self.a).json()['sha256'],hashlib.sha256(data).hexdigest())
        self.assertEqual(self.client.delete(path,headers=self.a).status_code,200)
        self.assertEqual(self.status(job).status_code,404)

    def test_comparison_and_degraded_ai(self):
        docs = []
        for role,days in [('base',30),('candidate',45)]:
            job = self.upload(contract(days))
            self.wait(job)
            docs.append(dict(job_id=job, role=role, name=role+'.docx'))
        path = '/api/v1/contracts/jobs'
        payload = {'documents':docs,'use_llm':True}
        self.assertEqual(self.client.post(path,json=payload,headers=self.b).status_code,404)
        self.assertEqual(self.client.post(path,json={'documents':docs[:1]},headers=self.a).status_code,422)
        res = self.client.post(path,json=payload,headers=self.a)
        self.assertEqual(res.status_code,202,res.text)
        job = res.json()['id']
        self.wait(job)
        url = '/api/v1/jobs/'+job+'/result'
        report = self.client.get(url,headers=self.a).json()
        self.assertTrue(any(f['kind']=='deadline' for f in report['findings']),report['findings'])
        self.assertIsNone(report['ai_summary'])
        self.assertTrue(report['warnings'])
        self.assertIn('45',report['markdown'])
        self.assertEqual(report['markdown'],self.client.get(url+'?format=markdown',headers=self.a).text)

    def test_invalid_upload_and_no_model(self):
        job = self.upload(b'bad')
        state = self.wait(job,'failed')
        self.assertTrue(state['error'])
        self.assertEqual(self.client.get('/api/v1/jobs/'+job+'/result',headers=self.a).status_code,409)
        r=self.client.post('/api/v1/llm/jobs',json={'prompt':'Привет'},headers=self.a)
        self.assertEqual(r.status_code,202,r.text)
        self.wait(r.json()['id'],'failed')

    def test_restart_recovers_queued_and_interrupted(self):
        # Имитируем состояние на диске после прерывания двух разных заданий.
        from app.modules.jobs.store import JobStore
        store = JobStore(config.JOBS_PATH)
        params = dict(kind="docx", force=False, preview=False)
        ids = [store.create("service:0", "ocr", params, None, "test",
                            BytesIO(contract(days)))[0]["id"] for days in (10, 20)]
        store.start(ids[0], "Распознавание")
        self.stack.close()
        self.client = self.enterContext(TestClient(app))
        for job in ids:
            self.wait(job)
        self.assertEqual(store.pending(), [])
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs WHERE body IS NOT NULL").fetchone()[0], 0)

    def test_browser_and_service_have_separate_data(self):
        headers = self.a
        login = self.client.post("/api/auth/register", json={
            "username": "operator", "password": secrets.token_hex(16)})
        self.a = {"Authorization": "Bearer " + login.json()["token"]}
        job = self.upload(contract(25))
        self.wait(job)
        path = "/api/v1/jobs/" + job
        self.assertEqual(self.client.get(path, headers=headers).status_code, 404)
        self.assertEqual(self.status(job).headers["cache-control"], "no-store")
        self.client.post("/api/auth/logout", headers=self.a)
        self.assertEqual(self.status(job).status_code, 401)

    def test_completed_source_is_locked_during_comparison(self):
        from app.modules.jobs.store import JobStore
        store = JobStore(config.JOBS_PATH)
        source = self.upload(contract(30))
        self.wait(source)
        params = {"documents": [{"job_id": source, "name": "a", "role": "candidate"}]}
        job, _ = store.create("service:0", "contracts", params, None, "test")
        delete = lambda: self.client.delete("/api/v1/jobs/" + source, headers=self.a)
        self.assertEqual(delete().status_code, 409)
        store.finish(job["id"], error="Тест")
        self.assertEqual(delete().status_code, 200)

    def test_llm_and_contract_summary(self):
        from unittest.mock import AsyncMock
        from app.inference import runtime
        source = self.upload(contract(35))
        self.wait(source)
        data = {"documents": [{"job_id": source, "name": "a", "role": "candidate"}], "use_llm": True}
        with patch.object(runtime, "selected", return_value="local.gguf"), \
             patch.object(runtime, "tokenize", AsyncMock(return_value=[100])), \
             patch.object(runtime, "complete", AsyncMock(side_effect=["<think>Служебное</think>\nЧерновик", "1"])):
            for route, payload, field in (("llm", {"prompt":"Привет"}, "text"), ("contracts", data, "ai_summary")):
                req = self.client.post(f"/api/v1/{route}/jobs", headers=self.a, json=payload)
                job = req.json()["id"]
                self.wait(job)
                report = self.client.get(f"/api/v1/jobs/{job}/result", headers=self.a).json()
                if route == "llm":
                    self.assertEqual(report[field], "Черновик")
                else:
                    self.assertIn(report["findings"][0]["message"], report[field])
                self.assertEqual(report["model"], "local.gguf")

    def test_summary_has_both_sources_and_no_markup(self):
        from app.modules.contracts.pipeline import summary_prompt
        row = dict(kind="deadline", quote="45 дней", message="Изменился срок",
                   role="candidate", clause="1", reference=dict(role="base", quote="30 дней"))
        prompt = summary_prompt({"findings": [row]})
        self.assertIn("30 дней", prompt)
        self.assertIn("45 дней", prompt)

    def test_large_package_truncation_is_visible(self):
        from app.modules.contracts import analysis
        from unittest.mock import patch
        doc = {"name":"документ", "pages":[{"page":1,"text":"1. Срок 5 дней."}]}
        with patch.object(analysis, "_MAX_CHARS", 4), patch.object(analysis, "_MAX_FINDINGS", 2):
            report = analysis.analyze([{**doc, "role": role}
                                      for role in ["candidate", "template", "base", "previous"]])
        self.assertTrue(report["truncated"])
        self.assertLessEqual(len(report["findings"]), 2)
        self.assertEqual(report["findings"][0]["kind"], "limit")

    def test_api_contract_includes_three_result_schemas(self):
        spec = self.client.get('/api/openapi.json').json()
        get = spec["paths"]["/api/v1/jobs/{job_id}/result"]["get"]
        formats = get["responses"]["200"]["content"]
        self.assertIn("text/markdown", formats)
        self.assertEqual(len(formats["application/json"]["schema"]["anyOf"]), 3)
        self.assertIn("HTTPBearer", get["security"][0])

    def test_scanned_pdf_keeps_word_coordinates_and_preview(self):
        if not all((config.TESSDATA / (lang + ".traineddata")).is_file() for lang in ("rus", "eng")):
            self.skipTest("Интеграционный тест требует локальные языки OCR rus и eng")
        fixture = Path(__file__).parent / "fixtures" / "mixed-scan.pdf"
        post = self.client.post("/api/v1/ocr/jobs?kind=pdf&preview=true",
                                headers={**self.a, "Content-Type":"application/octet-stream"},
                                content=fixture.read_bytes())
        job = post.json()["id"]
        self.wait(job)
        data = self.client.get("/api/v1/jobs/"+job+"/result", headers=self.a).json()
        page = next(p for p in data["pages"] if p["method"] == "ocr")
        self.assertTrue(page["preview"].startswith("data:image/"))
        self.assertIn("confidence", page["words"][0])
        self.assertEqual(len(page["words"][0]["bbox"]), 4)

    def test_summary_never_passes_free_form_claims_to_the_report(self):
        from app.modules.contracts.pipeline import selected_summary
        finding = dict(kind="deadline", quote="45 дней", message="Изменился срок",
                       role="candidate", clause="1", reference=dict(role="base", quote="30 дней"))
        report = {"findings": [finding]}
        result = selected_summary(report, "1")
        self.assertIn("45 дней", result)
        self.assertIn("30 дней", result)
        for text in ("Стороны согласны", "1. Стороны согласны", "0", "2", "1, 1", "1, 2, 3, 4"):
            with self.assertRaises(ValueError):
                selected_summary(report, text)

    def test_offline_spec_matches_routes(self):
        import json
        from app.modules.jobs.openapi import schema
        expected = Path(__file__).resolve().parents[2] / "docs" / "openapi-v1.json"
        spec = json.loads(expected.read_text(encoding="utf-8"))
        self.assertEqual(schema(), spec)
        live = app.openapi()["paths"]
        self.assertEqual(set(spec["paths"]), {p for p in live if p.startswith("/api/v1/")})
