"""Проверка отдельного процесса LLM через локальные ASGI-приложения без портов и GPU."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.core import config
from app.inference import runtime, transport, worker
from app.main import app


class FakeModel:
    """Весов нет. Вместо ответа модели возвращаем реально полученные параметры."""
    def __init__(self, **options):
        self.filename = Path(options["model_path"]).name
        self.ctx = options["n_ctx"]

    def tokenize(self, data, **kwargs):
        return list(data)

    def create_chat_completion(self, **args):
        for chunk in (self.filename, f" {self.ctx}", f" {args['temperature']}\n"):
            yield {"choices": [{"delta": {"content": chunk}}]}

    def close(self):
        pass


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(transport, "key_file", return_value=home / "worker.key"))
        self.enterContext(patch.multiple(config, MODELS_DIR=home, AI_LLM_MODE="worker",
                                         DB_DRIVER="sqlite", SQLITE_PATH=home / "chat.sqlite",
                                         JOBS_PATH=home / "jobs.sqlite", LDAP_URL="", create=True))
        for name in ("b.gguf", "a.gguf"):
            (home / name).touch()
        self.enterContext(patch.object(runtime, "load_model", FakeModel))
        self.enterContext(patch.object(worker, "check_dependencies"))
        self.local = self.enterContext(TestClient(worker.app))
        self.client = self.enterContext(TestClient(app))
        self.http = httpx.MockTransport(self.delegate)
        self.connection = transport._connection()
        self.enterContext(patch.object(transport, "_connection", return_value={**self.connection, "transport": self.http}))
        self.settings = dict(model_name="b.gguf", n_ctx=4096, n_gpu_layers=0,
                             max_tokens=50, temperature=0.1, system_prompt="do not send settings")
        self.msg = [{"role": "user", "content": "Проверка"}]

    def delegate(self, request):
        self.assertEqual(request.url.host, "127.0.0.1")
        self.assertEqual(request.url.port, 8001)
        self.assertNotIn(b"do not send settings", request.content)
        res = self.local.request(request.method, request.url.path, content=request.content, headers=request.headers)
        return httpx.Response(res.status_code, content=res.content)

    async def test_tokenize_generation_switch_and_zero_temperature(self):
        self.assertTrue(runtime.worker_available())
        self.assertEqual(await runtime.tokenize(["A", "B"], self.settings), [1, 1])
        self.assertEqual(await runtime.complete(self.msg, self.settings, temperature=0), "b.gguf 4096 0.0\n")
        self.assertTrue(runtime.list_models()[1]["loaded"])
        another = dict(self.settings, model_name="a.gguf", n_ctx=1024)
        self.assertEqual(await runtime.complete(self.msg, another), "a.gguf 1024 0.1\n")
        self.assertTrue(runtime.list_models()[0]["loaded"])
        self.assertFalse(runtime.list_models()[1]["loaded"])

    def test_worker_health_without_credentials_omits_model_and_proof(self):
        for headers in ({}, {"X-LLM-Challenge": "a" * 32}):
            self.assertEqual(set(self.local.get("/health", headers=headers).json()), {"ok"})

    async def test_no_secret_and_unknown_model(self):
        for endpoint in ("/tokenize", "/chat"):
            response = self.local.post(endpoint, json={})
            self.assertEqual(response.status_code, 401)
        with self.assertRaises(RuntimeError):
            await runtime.tokenize(["A"], dict(self.settings, model_name="../other.gguf"))
        self.assertFalse(any(m["loaded"] for m in runtime.list_models()))

    async def test_wrong_listener_gets_no_document_or_key(self):
        seen = []

        def wrong(request):
            seen.append(request)
            return httpx.Response(200, json={"ok": True})

        with patch.object(transport, "_connection", return_value={**self.connection, "transport": httpx.MockTransport(wrong)}):
            self.assertFalse(runtime.worker_available())
            with self.assertRaises(RuntimeError):
                await runtime.complete(self.msg, self.settings)
        self.assertTrue(seen)
        for request in seen:
            self.assertEqual(request.method, "GET")
            self.assertNotIn("Authorization", request.headers)
            self.assertFalse(request.content)

    async def test_truncated_stream_never_becomes_a_complete_message(self):
        def interrupted(request):
            if request.method == "GET":
                return self.delegate(request)
            return httpx.Response(200, content=json.dumps({"delta": "часть"}).encode() + b"\n")

        with patch.object(transport, "_connection", return_value={**self.connection, "transport": httpx.MockTransport(interrupted)}):
            with self.assertRaises(RuntimeError):
                await runtime.complete(self.msg, self.settings)

    def test_disconnect_before_saving_to_chat(self):
        creds = {"username": "worker-test", "password": "unittest-password"}
        token = self.client.post("/api/auth/register", json=creds).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        dialog = self.client.post("/api/dialogs", headers=headers, json={}).json()
        path = f"/api/dialogs/{dialog['id']}/messages"

        def offline(request):
            raise httpx.ConnectError("worker unavailable")

        with patch.object(transport, "_connection", return_value={**self.connection, "transport": httpx.MockTransport(offline)}):
            self.assertFalse(self.client.get("/api/llm/health", headers=headers).json()["ok"])
            self.assertEqual(self.client.post(path, headers=headers, json={"content": "тест"}).status_code, 503)
            self.assertEqual(self.client.get(path, headers=headers).json(), [])
        stream = self.client.post(path, headers=headers, json={"content": "тест"})
        self.assertIn("event: done", stream.text)
