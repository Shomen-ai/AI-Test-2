"""Именованные FIFO-очереди одного процесса. Все операции реестра идут в цикле событий API."""
import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from functools import partial
from typing import Awaitable, Callable


class ClientGone(Exception):
    """Клиент отключился до начала обработки."""


@dataclass
class _Lane:
    concurrency: int
    running: int = 0
    # Отмена произвольной заявки не требует обхода всей очереди.
    waiting: OrderedDict[asyncio.Future, None] = field(default_factory=OrderedDict)

    def admit(self, ready):
        if self.running < self.concurrency:
            self.running += 1
            ready.set_result(None)
        else:
            self.waiting[ready] = None

    def release(self, ready):
        # Между передачей места и пробуждением задачи возможна отмена.
        # Готовность означает владение местом даже в этом коротком промежутке.
        if not ready.done():
            del self.waiting[ready]
        elif self.waiting:
            next_ready, _ = self.waiting.popitem(last=False)
            next_ready.set_result(None)
        else:
            self.running -= 1


class Turn:
    """Одно зарезервированное место, действующее до выхода из контекста."""

    def __init__(self, lane: _Lane):
        self._lane = lane
        self._ready = asyncio.get_running_loop().create_future()
        self._job = None
        self._active = False
        self._closed = False
        lane.admit(self._ready)
        self.queued = not self._ready.done()

    async def wait(self, disconnected: Callable[[], Awaitable[bool]] | None = None):
        if self._closed or self._active:
            raise RuntimeError("Одно место можно занять только один раз")
        # asyncio.wait не отменяет сигнал готовности при отмене HTTP-запроса.
        # Читаем состояние соединения только после полного получения тела запроса.
        interval = 0.25
        while True:
            if disconnected:
                # Внутренний CancelScope проверки ASGI может поглотить внешнюю отмену.
                task = asyncio.current_task()
                pending = task.cancelling()
                gone = await disconnected()
                if task.cancelling() > pending:
                    raise asyncio.CancelledError
                if gone:
                    raise ClientGone
            if self._ready.done():
                self._active = True
                return
            # Сигнал будит сразу. Таймер нужен только для проверки соединения.
            await asyncio.wait([self._ready], timeout=interval if disconnected else None)
            interval = min(interval * 2, 2)

    async def run_sync(self, func, /, *args, **kwargs):
        """Запуск блокирующей функции. Отмена запроса не останавливает нативный поток."""
        if not self._active or (self._job is not None and not self._job.done()):
            raise RuntimeError("Нужно свободное место внутри активного контекста очереди")
        self._job = asyncio.get_running_loop().run_in_executor(None, partial(func, *args, **kwargs))
        return await asyncio.shield(self._job)

    def _release(self, job):
        if job is not None and not job.cancelled():
            job.exception()  # Забираем и ошибку фонового вызова после отключения клиента.
        self._lane.release(self._ready)

    def _finish(self):
        self._closed = True
        self._active = False
        if self._job is not None and not self._job.done():
            self._job.add_done_callback(self._release)
        else:
            self._release(self._job)


class QueueRegistry:
    """Приложение регистрирует очереди при запуске API."""

    def __init__(self):
        self._lanes: dict[str, _Lane] = {}

    def register(self, name: str, *, concurrency=1):
        if not name or name in self._lanes:
            raise ValueError(f"Пустое или повторное имя очереди: {name!r}")
        if type(concurrency) is not int or concurrency < 1:
            raise ValueError(f"Некорректная степень параллелизма очереди {name}")
        self._lanes[name] = _Lane(concurrency)

    @contextmanager
    def reserve(self, name: str):
        """Зарезервировать место до загрузки файла. После чтения нужно вызвать await turn.wait()."""
        turn = Turn(self._lanes[name])
        try:
            yield turn
        finally:
            turn._finish()

    @asynccontextmanager
    async def slot(self, name: str, *, disconnected=None):
        """Основной интерфейс для уже подготовленной задачи, включая потоковые ответы."""
        with self.reserve(name) as turn:
            await turn.wait(disconnected)
            yield turn

    async def run_sync(self, name, func, /, *args, **kwargs):
        """Сокращённый вызов для одной блокирующей операции с готовыми аргументами."""
        async with self.slot(name) as turn:
            return await turn.run_sync(func, *args, **kwargs)

    def snapshot(self):
        """Документы, запросы и идентификаторы не раскрываются."""
        return [
            dict(name=name, running=lane.running, waiting=len(lane.waiting),
                 concurrency=lane.concurrency)
            for name, lane in self._lanes.items()
        ]
