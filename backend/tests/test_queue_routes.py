"""Конкурентные запросы к одному экземпляру API с временной SQLite."""
import hashlib
import os
import secrets
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import Request
from fastapi.testclient import TestClient

from app.core import config
from app.core.queues import ClientGone, QueueRegistry
from app.inference import runtime
from app.main import app
from app.modules.diagnostics import service as diagnostics
from app.modules.ocr import recognize, routes

if __package__:
    from .test_platform import FIXTURES, TestModel
else:  # unittest discover -s tests
    from test_platform import FIXTURES, TestModel


class UploadDisconnectTest(unittest.IsolatedAsyncioTestCase):
    async def test_disconnect_mid_upload_releases_file_and_slot(self):
        queues = QueueRegistry()
        queues.register("ocr")
        messages = iter([
            {"type": "http.request", "body": b"part", "more_body": True},
            {"type": "http.disconnect"},
        ])

        async def receive():
            return next(messages)

        request = Request({
            "type": "http", "app": SimpleNamespace(state=SimpleNamespace(queues=queues)),
            "headers": [(b"content-type", b"application/octet-stream")],
        }, receive)
        with tempfile.TemporaryFile() as upload, patch.object(tempfile, "TemporaryFile", return_value=upload):
            with self.assertRaises(ClientGone):
                await routes.process("pdf", request, {})
            self.assertTrue(upload.closed)
        self.assertEqual(queues.snapshot()[0]["running"], 0)


class QueueRoutesTest(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (home / "test.gguf").touch()
        self.enterContext(patch.multiple(
            config, DB_DRIVER="sqlite", JOBS_PATH=None, SERVICE_KEY_HASHES={}, SQLITE_PATH=home / "db.sqlite", MODELS_DIR=home,
            LDAP_URL="", ADMIN_IDS=frozenset({1}),
        ))
        self.enterContext(patch.object(runtime, "load_model", TestModel))
        for probe in ("gpu", "llama", "ocr"):
            self.enterContext(patch.object(diagnostics, probe, return_value=("ok", "")))
        self.client = self.enterContext(TestClient(app))
        self.password = secrets.token_urlsafe(16)
        self.admin = self.login("admin")
        self.other = self.login("other")
        self.started, self.release = Event(), Event()

    def login(self, username, mode="register"):
        response = self.client.post("/api/auth/" + mode, json={
            "username": username, "password": self.password,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": "Bearer " + response.json()["token"]}

    def dialog(self, headers):
        response = self.client.post("/api/dialogs", headers=headers, json={})
        self.assertEqual(response.status_code, 200, response.text)
        return f"/api/dialogs/{response.json()['id']}/messages"

    def pause_worker(self):
        self.started.set()
        if not self.release.wait(15):
            raise TimeoutError("Не получен сигнал завершения обработки")

    def counts(self):
        response = self.client.get("/api/admin/diagnostics", headers=self.admin)
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()
        self.assertIn("queues", report)
        queues = [row for row in report["queues"] if row["name"] in ("ocr", "llm")]
        self.assertCountEqual([row["name"] for row in queues], ["ocr", "llm"])
        for row in queues:
            self.assertEqual(set(row), {"name", "running", "waiting", "concurrency"})
            for key in ("running", "waiting", "concurrency"):
                self.assertIs(type(row[key]), int)
            self.assertEqual(row["concurrency"], 1)
        return {row["name"]: (row["running"], row["waiting"]) for row in queues}

    def enqueue(self, name, submit, headers, payload, position):
        waiting = self.pool.submit(submit, headers, payload)
        expected = {"ocr": (0, 0), "llm": (0, 0)}
        expected[name] = (1, position)
        deadline = time.monotonic() + 5
        while (counts := self.counts()) != expected:
            if waiting.done() or time.monotonic() >= deadline:
                self.fail(f"Запрос не встал в очередь {name} на место {position}: {counts}")
            time.sleep(0.01)
        return waiting

    def start_worker(self, submit, first):
        # Даже при ошибке проверки разблокируем поток до остановки пула и снятия подмен.
        self.pool = self.enterContext(ThreadPoolExecutor(max_workers=16))
        self.addCleanup(self.release.set)
        active = self.pool.submit(submit, self.admin, first)
        self.assertTrue(self.started.wait(5), "Первый обработчик не запустился")
        return active

    def prepare_pdf(self):
        first = (FIXTURES / "printed-ru.pdf").read_bytes()
        second = (FIXTURES / "mixed-scan.pdf").read_bytes()
        self.read_order = []

        def read_pages(data, folder, force, preview):
            self.read_order.append(data)
            if data == first:
                self.pause_worker()
            return [recognize.native_page(1, "Текст", [])]

        self.enterContext(patch.object(recognize, "pdf_pages", read_pages))
        return first, second

    def upload(self, headers, data):
        return self.client.post("/api/ocr/pdf", content=data, headers={
            **headers, "Content-Type": "application/octet-stream",
        })

    def test_pdf_waits_without_blocking_chat(self):
        first, second = self.prepare_pdf()
        active = self.start_worker(self.upload, first)
        documents = [second + f"\n% {i}\n".encode() for i in range(12)]
        waiting = [self.enqueue("ocr", self.upload, self.other, data, i)
                   for i, data in enumerate(documents, 1)]
        chat = self.client.post(self.dialog(self.other), headers=self.other, json={"content": "Привет"})
        self.assertEqual(chat.status_code, 200, chat.text)
        self.assertIn("event: done", chat.text)
        self.assertFalse(active.done())
        self.assertFalse(any(task.done() for task in waiting))
        self.release.set()
        for request, data in zip([active, *waiting], [first, *documents], strict=True):
            response = request.result(timeout=5)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(self.read_order, [first, *documents])
        self.assertEqual(self.counts(), {"ocr": (0, 0), "llm": (0, 0)})

    def prepare_chat(self):
        generate = TestModel.create_chat_completion

        def delayed(model, **kwargs):
            self.pause_worker()
            yield from generate(model, **kwargs)

        self.enterContext(patch.object(TestModel, "create_chat_completion", delayed))
        return self.dialog(self.admin), self.dialog(self.other), self.dialog(self.admin)

    def send(self, headers, url):
        return self.client.post(url, headers=headers, json={"content": "Вопрос"})

    def history(self, headers, url):
        response = self.client.get(url, headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        return [(row["role"], row["content"]) for row in response.json()]

    def test_chat_waits_before_saving_and_streams_each_reply(self):
        first, second, third = self.prepare_chat()
        active = self.start_worker(self.send, first)
        requests = [(active, self.admin, first)]
        dialogs = [(self.other, second), (self.admin, third)]
        dialogs.extend((self.other, self.dialog(self.other)) for _ in range(10))
        for i, (headers, url) in enumerate(dialogs, 1):
            waiting = self.enqueue("llm", self.send, headers, url, i)
            self.assertEqual(self.history(headers, url), [])
            requests.append((waiting, headers, url))
        self.release.set()
        for request, headers, url in requests:
            stream = request.result(timeout=5)
            self.assertEqual(stream.status_code, 200, stream.text)
            self.assertIn("event: done", stream.text)
            self.assertEqual(self.history(headers, url), [
                ("user", "Вопрос"), ("assistant", "Модель test.gguf"),
            ])
        self.assertEqual(self.counts(), {"ocr": (0, 0), "llm": (0, 0)})

    def logout_while_waiting(self, name, submit, first, second, third):
        active = self.start_worker(submit, first)
        waiting = self.enqueue(name, submit, self.other, second, 1)
        following = self.enqueue(name, submit, self.admin, third, 2)
        logout = self.client.post("/api/auth/logout", headers=self.other)
        self.assertEqual(logout.status_code, 200, logout.text)
        self.assertFalse(waiting.done())
        self.release.set()
        self.assertEqual(active.result(timeout=5).status_code, 200)
        self.assertEqual(waiting.result(timeout=5).status_code, 401)
        response = following.result(timeout=5)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.counts(), {"ocr": (0, 0), "llm": (0, 0)})
        return response

    def test_logout_skips_queued_chat_without_saving(self):
        first, second, third = self.prepare_chat()
        stream = self.logout_while_waiting("llm", self.send, first, second, third)
        self.assertIn("event: done", stream.text)
        self.assertEqual(self.history(self.login("other", "login"), second), [])

    def test_logout_skips_queued_pdf_and_admits_next_upload(self):
        first, second = self.prepare_pdf()
        third = (FIXTURES / "text-then-blank.pdf").read_bytes()
        response = self.logout_while_waiting("ocr", self.upload, first, second, third)
        self.assertEqual(response.json()["sha256"], hashlib.sha256(third).hexdigest())

    def test_waiting_document_is_on_disk_and_closed_after_logout(self):
        first, second = self.prepare_pdf()
        active = self.start_worker(self.upload, first)
        upload = self.enterContext(tempfile.TemporaryFile())
        with patch.object(tempfile, "TemporaryFile", return_value=upload):
            waiting = self.enqueue("ocr", self.upload, self.other, second, 1)
            deadline = time.monotonic() + 2
            while os.fstat(upload.fileno()).st_size != len(second):
                if time.monotonic() >= deadline:
                    self.fail("Ожидающий файл не записан на диск")
                time.sleep(0.01)
        self.assertEqual(self.client.post("/api/auth/logout", headers=self.other).status_code, 200)
        self.release.set()
        self.assertEqual(active.result(timeout=5).status_code, 200)
        self.assertEqual(waiting.result(timeout=5).status_code, 401)
        self.assertTrue(upload.closed)

    def test_storage_error_and_oversize_release_the_slot(self):
        with patch.object(tempfile, "TemporaryFile", side_effect=OSError("private path")):
            response = self.upload(self.other, b"document")
        self.assertEqual(response.status_code, 503)
        self.assertIn("error", response.json())
        self.assertNotIn("private path", response.text)
        oversized = b"x" * (20 * 1024 * 1024 + 1)
        self.assertEqual(self.upload(self.other, oversized).status_code, 413)
        self.assertEqual(self.counts()["ocr"], (0, 0))
