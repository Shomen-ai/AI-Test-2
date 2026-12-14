"""Интеграционные проверки платформы с временной БД и заменой только весов модели."""
from pathlib import Path
from io import BytesIO
import secrets
import tempfile

from docx import Document
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core import config, db
from app.main import app
from app.inference import runtime

FIXTURES = Path(__file__).parent / "fixtures"


class TestModel:
    """Запоминает параметры и имитирует генерацию без GPU."""
    def __init__(self, **options):
        self.name = Path(options["model_path"]).name

    def close(self):
        pass

    def tokenize(self, data, **kwargs):
        return list(data)

    def create_chat_completion(self, **args):
        yield {"choices": [{"delta": {"content": "Модель " + self.name}}]}


class PlatformTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        for name in ("a.gguf", "z.gguf"):
            (home / name).touch()
        self.enterContext(patch.multiple(config, DB_DRIVER="sqlite", JOBS_PATH=None, SERVICE_KEY_HASHES={}, SQLITE_PATH=home/"db.sqlite",
                                         ADMIN_IDS=frozenset({1}), MODELS_DIR=home, LDAP_URL=""))
        self.enterContext(patch.object(runtime, "load_model", TestModel))
        self.client = self.enterContext(TestClient(app))
        self.password = secrets.token_urlsafe(16)
        self.first = self.login("first")
        self.other = self.login("second")
        self.second = self.login("first","login")

    def login(self, name, mode="register"):
        res = self.client.post("/api/auth/"+mode, json={"username": name, "password": self.password})
        self.assertEqual(res.status_code, 200, res.text)
        return {"Authorization": "Bearer " + res.json()["token"]}

    def test_admin_only(self):
        client = self.client
        self.assertTrue(client.get("/api/auth/me", headers=self.first).json()["is_admin"])
        self.assertFalse(client.get("/api/auth/me", headers=self.other).json()["is_admin"])
        for url in ("/api/admin/settings","/api/admin/models","/api/admin/diagnostics"):
            self.assertEqual(client.get(url).status_code,401)
            self.assertEqual(client.get(url, headers=self.other).status_code,403)
        self.assertEqual(client.put("/api/admin/settings",headers=self.other,json={"temperature":0}).status_code,403)
        with patch.object(config, "ADMIN_IDS", frozenset()):
            self.assertEqual(client.get("/api/admin/settings",headers=self.first).status_code,403)

    def test_diagnostics_reports_missing_languages_and_empty_models(self):
        from app.modules.ocr import recognize

        with patch.object(recognize, "TESSDATA", config.MODELS_DIR):
            res = self.client.get("/api/admin/diagnostics", headers=self.first)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["cache-control"], "no-store")
        self.assertNotIn(str(config.MODELS_DIR), res.text)
        self.assertNotIn(self.first["Authorization"].split()[1], res.text)
        report = res.json()
        checks = {item["id"]: item for item in report["checks"]}
        self.assertEqual(checks["database"]["status"], "ok")
        self.assertEqual(checks["ocr"]["status"], "error")
        self.assertIn("rus", checks["ocr"]["detail"])
        self.assertIn("eng", checks["ocr"]["detail"])
        self.assertEqual(checks["gguf"]["status"], "warning")
        self.assertEqual(report["models"], [
            {"name": "a.gguf", "size_mb": 0, "loaded": False},
            {"name": "z.gguf", "size_mb": 0, "loaded": False},
        ])

    def test_per_session_and_logout(self):
        c = self.client
        url = "/api/admin/settings"
        def read(headers):
            return c.get(url, headers=headers).json()["values"]
        base = read(self.first)
        res = c.put(url,headers=self.first,json={"temperature":0.1,"model_name":"z.gguf","system_prompt":"Тест"})
        self.assertEqual(res.status_code,200,res.text)
        self.assertEqual(read(self.first)["temperature"],0.1)
        self.assertEqual(base,read(self.second))
        self.assertEqual(c.put(url,headers=self.first,json={"is_admin":True}).status_code,422)
        self.assertEqual(c.put(url,headers=self.first,json={"model_name":"other.gguf"}).status_code,422)
        self.assertEqual(c.put(url,headers=self.first,json={"n_ctx":512,"max_tokens":800}).status_code,422)
        self.assertEqual(c.post("/api/auth/logout",headers=self.first).status_code,200)
        self.assertEqual(c.get(url,headers=self.first).status_code,401)
        self.assertEqual(read(self.login("first","login")),base)

    def test_chat_switching_and_ownership(self):
        c = self.client
        c.put("/api/admin/settings",headers=self.first,json={"model_name":"z.gguf"})
        for headers, name in [(self.first,"z.gguf"),(self.other,"a.gguf"),(self.second,"a.gguf")]:
            dialog = c.post("/api/dialogs",headers=headers,json={}).json()
            url = f"/api/dialogs/{dialog['id']}/messages"
            stream = c.post(url,headers=headers,json={"content":"Привет"})
            self.assertIn("event: done",stream.text)
            self.assertEqual(c.get(url,headers=headers).json()[1]["content"],"Модель "+name)
            self.assertEqual(c.get(url,headers=self.other if headers!=self.other else self.first).status_code,404)

    def test_ocr(self):
        c=self.client
        raw=(FIXTURES/"mixed-scan.pdf").read_bytes()
        url="/api/ocr/pdf?preview=1"
        headers={**self.other,"Content-Type":"application/octet-stream"}
        self.assertEqual(c.post(url,content=raw).status_code,401)
        self.assertEqual(c.post(url,headers=self.other,content=raw).status_code,415)
        self.assertEqual(c.post(url,headers=headers,content=b"broken").status_code,422)
        res=c.post(url,headers=headers,content=raw)
        self.assertEqual(res.status_code,200,res.text[:100])
        page=res.json()["pages"][0]
        self.assertIn("150 000 рублей",page["text"])
        self.assertTrue(page["preview"].startswith("data:image/"))
        self.assertTrue(page["numbers_differ"])

    def test_expired_session(self):
        token = self.first["Authorization"].split()[1]
        db.execute("UPDATE dpis_sessions SET expires_at='2000-01-01' WHERE token=:t", {"t": token})
        for url in ("/api/auth/me", "/api/admin/settings"):
            self.assertEqual(self.client.get(url, headers=self.first).status_code, 401)
            self.assertEqual(self.client.get(url, headers=self.second).status_code, 200)

    def test_docx_preserves_paragraph_and_table(self):
        doc = Document()
        doc.add_paragraph("Срок оплаты")
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Этап"
        table.cell(0, 1).text = "Дни"
        table.cell(1, 0).text = "Приёмка"
        table.cell(1, 1).text = "15"
        output = BytesIO()
        doc.save(output)
        headers = {**self.other, "Content-Type": "application/octet-stream"}
        response = self.client.post("/api/ocr/docx", content=output.getvalue(), headers=headers)
        self.assertEqual(response.status_code, 200)
        page = response.json()["pages"][0]
        self.assertEqual(page["method"], "docx")
        self.assertIn("Срок оплаты\n| Этап | Дни |", page["text"])
        self.assertIn("| Приёмка | 15 |", page["text"])
