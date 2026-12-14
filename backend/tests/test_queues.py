"""Именованные очереди проверяем без БД, браузера и нативных моделей."""
import asyncio
import threading
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from app.core.queues import ClientGone, QueueRegistry


class QueueTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.queues = QueueRegistry()
        self.queues.register("ocr")
        self.queues.register("llm")

    def state(self, name="ocr"):
        row = next(item for item in self.queues.snapshot() if item["name"] == name)
        return row["running"], row["waiting"]

    async def test_fifo_many_waiters_cancellation_and_independent_names(self):
        order = []

        async def submit(i):
            async with self.queues.slot("ocr"):
                self.assertEqual(self.state()[0], 1)
                order.append(i)
                await asyncio.sleep(0)

        async with self.queues.slot("ocr"):
            tasks = [asyncio.create_task(submit(i)) for i in range(128)]
            await asyncio.sleep(0)
            queued = self.state()
            async with self.queues.slot("llm"):
                self.assertEqual(self.state("llm"), (1, 0))
            tasks[1].cancel()
            with self.assertRaises(asyncio.CancelledError):
                await tasks[1]
            del tasks[1]
        results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 5)
        self.assertEqual(queued, (1, 128))
        self.assertEqual(results, [None] * 127)
        self.assertEqual(order, [0, *range(2, 128)])
        self.assertEqual(self.state(), (0, 0))

    async def test_waiting_a_day_does_not_expire_a_reservation(self):
        loop = asyncio.get_running_loop()
        with ExitStack() as stack:
            async with self.queues.slot("ocr"):
                second = stack.enter_context(self.queues.reserve("ocr"))
                self.assertTrue(second.queued)
            # Переносим часы только на проверку готового места, не затрагивая таймеры цикла.
            with patch.object(loop, "time", return_value=loop.time() + 86400):
                await second.wait()
            self.assertEqual(await second.run_sync(int, "42"), 42)

    async def test_disconnect_and_early_failure(self):
        self.queues.register("short")

        async def gone():
            return True

        async with self.queues.slot("short"):
            with self.assertRaises(ClientGone):
                async with self.queues.slot("short", disconnected=gone):
                    self.fail("Клиент отключился")
            self.assertEqual(self.state("short"), (1, 0))
        with self.assertRaises(ValueError):
            async with self.queues.slot("short"):
                raise ValueError("Ошибка задачи")
        self.assertEqual(self.state("short"), (0, 0))

    async def test_cancel_after_handoff(self):
        async def waiting():
            async with self.queues.slot("ocr"):
                pass

        async with self.queues.slot("ocr"):
            first = asyncio.create_task(waiting())
            second = asyncio.create_task(waiting())
            await asyncio.sleep(0)
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        await asyncio.wait_for(second, 1)
        self.assertEqual(self.state(), (0, 0))

    async def test_native_call_keeps_slot_after_cancellation(self):
        started = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()

        def native():
            loop.call_soon_threadsafe(started.set)
            release.wait(5)

        async def process():
            async with self.queues.slot("ocr") as turn:
                await turn.run_sync(native)

        task = asyncio.create_task(process())
        try:
            await asyncio.wait_for(started.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(self.state(), (1, 0))
        finally:
            release.set()
        async with self.queues.slot("ocr"):
            self.assertEqual(self.state(), (1, 0))
        self.assertEqual(self.state(), (0, 0))

    async def test_registration(self):
        for invalid in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                self.queues.register("bad", concurrency=invalid)
        with self.assertRaises(ValueError):
            self.queues.register("ocr")
        with self.assertRaises(KeyError):
            async with self.queues.slot("typo"):
                self.fail("Неизвестное имя")
        self.queues.register("parallel", concurrency=2)
        async with self.queues.slot("parallel"), self.queues.slot("parallel"):
            self.assertEqual(self.state("parallel"), (2, 0))
            with self.queues.reserve("parallel") as third:
                self.assertTrue(third.queued)
                self.assertEqual(self.state("parallel"), (2, 1))

    async def test_run_sync_by_name(self):
        def calculate(value, *, factor):
            return value * factor, threading.get_ident()

        value, thread = await self.queues.run_sync("ocr", calculate, 4, factor=3)
        self.assertEqual(value, 12)
        self.assertNotEqual(thread, threading.get_ident())
        self.assertEqual(self.state(), (0, 0))

    async def test_failed_reservation_and_handoff(self):
        with self.assertRaises(ValueError):
            with self.queues.reserve("ocr"):
                raise ValueError("Файл не прошёл проверку")
        self.assertEqual(self.state(), (0, 0))
        with self.queues.reserve("ocr") as turn:
            with self.assertRaises(RuntimeError):
                await turn.run_sync(int, "42")
            await turn.wait()
            self.assertEqual(await turn.run_sync(int, "42"), 42)
        with self.assertRaises(RuntimeError):
            await turn.wait()

    async def test_disconnect_probe_cannot_swallow_task_cancellation(self):
        # is_disconnected читает ASGI в собственном CancelScope.
        async def probe():
            asyncio.current_task().cancel()
            try:
                await asyncio.sleep(0)
            except asyncio.CancelledError:
                return False

        async def worker():
            async with self.queues.slot("ocr", disconnected=probe):
                return "unexpected"
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.create_task(worker())
        self.assertEqual(self.state(), (0, 0))
