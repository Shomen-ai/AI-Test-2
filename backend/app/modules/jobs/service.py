"""Восстановление работ и отправка в общие очереди монолита по ID."""
import asyncio
import logging
import sqlite3

from anyio import to_thread
from fastapi import HTTPException

from app.inference import runtime
from app.modules.chat.thinking import Splitter
from app.modules.contracts import pipeline
from app.modules.ocr.recognize import recognize, InvalidDocument, EngineUnavailable
from app.modules.settings.service import defaults

log = logging.getLogger(__name__)


class GenerationError(Exception):
    """Сообщение без текста запроса и системных путей."""


async def generate(prompt):
    settings = await to_thread.run_sync(defaults)
    model = runtime.selected(settings)
    if not model:
        raise GenerationError("Не найдена локальная модель GGUF.")
    length, = await runtime.tokenize([prompt], settings)
    budget = min(settings["max_tokens"], settings["n_ctx"] - length - 128)
    if budget <= 0:
        raise GenerationError("Запрос превышает контекст модели.")
    text = await runtime.complete([{"role": "user", "content": prompt}], settings,
                                  max_tokens=budget, temperature=0.1)
    splitter = Splitter()
    parts = splitter.feed(text) + splitter.flush()
    text = "".join(chunk for kind, chunk in parts if kind == "text").strip()
    if not text:
        raise GenerationError("Модель вернула пустой ответ.")
    return {"text": text, "markdown": text, "model": model}


class JobManager:
    def __init__(self, store, queues):
        self.store = store
        self.queues = queues
        self._tasks = set()
        self._lock = asyncio.Lock()

    async def start(self):
        for job_id, kind in await to_thread.run_sync(self.store.pending):
            self._schedule(job_id, kind)

    async def close(self):
        # Прерванные задания остаются в журнале. Перезапуск повторяет их с начала.
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def submit(self, owner, kind, params, key, digest, body):
        async with self._lock:
            try:
                job, created = await to_thread.run_sync(self.store.create, owner, kind, params, key, digest, body)
            except sqlite3.Error as exc:
                raise HTTPException(503, "Не удалось записать задание на диск") from exc
            if created:
                self._schedule(job["id"], kind)
            return job

    def _schedule(self, job_id, kind):
        task = asyncio.create_task(self._run(job_id, kind))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, job_id, kind):
        async with self.queues.slot(kind) as turn:
            try:
                result = await self._process(job_id, kind, turn)
                await turn.run_sync(self.store.finish, job_id, result)
                return
            except (InvalidDocument, EngineUnavailable, GenerationError) as exc:
                error = str(exc)
            except Exception as exc:
                log.error("Ошибка обработки %s (%s)", job_id, type(exc).__name__)
                error = "Не удалось обработать задание. Проверьте конфигурацию и свободное место."
            try:
                await turn.run_sync(self.store.finish, job_id, error=error)
            except sqlite3.Error:
                log.error("Ошибка записи статуса %s. Нужен перезапуск после восстановления БД.", job_id)

    async def _process(self, job_id, kind, turn):
        stage = {"ocr": "Распознавание", "contracts": "Сверка пунктов", "llm": "Генерация"}
        owner, params, data = await turn.run_sync(self.store.start, job_id, stage[kind])
        if kind == "ocr":
            return await turn.run_sync(recognize, data, **params)
        if kind == "llm":
            return await generate(params["prompt"])

        report = await turn.run_sync(pipeline.compare, self.store, owner, params["documents"])
        if params["use_llm"] and report["findings"]:
            # Единственный допустимый вложенный захват — contracts → llm.
            await turn.run_sync(self.store.stage, job_id, "Ожидание модели")
            async with self.queues.slot("llm"):
                await turn.run_sync(self.store.stage, job_id, "Сводка ИИ")
                try:
                    output = await generate(pipeline.summary_prompt(report))
                    summary = pipeline.selected_summary(report, output["text"])
                    report.update(ai_summary=summary, model=output["model"])
                    report["warnings"].append("ИИ выбирает до трёх замечаний из десяти. Проверьте также полный список.")
                except Exception:
                    report["warnings"].append("Сводка ИИ недоступна. Сохранены результаты сверки по правилам.")
        elif params["use_llm"]:
            report["warnings"].append("Нет замечаний для сводки ИИ.")
        report["markdown"] = await turn.run_sync(pipeline.markdown, report)
        return report
