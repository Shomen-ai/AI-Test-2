"""Отдельный локальный журнал SQLite. В очередях остаются только ID заданий."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from fastapi import HTTPException


PUBLIC = "id, kind, status, stage, created_at, updated_at, error"


def now():
    return datetime.now(timezone.utc).isoformat()


class JobStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.touch(mode=0o600, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL,
                    status TEXT NOT NULL, stage TEXT NOT NULL, error TEXT,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    request_key TEXT, digest TEXT NOT NULL, params TEXT, body BLOB, result TEXT,
                    UNIQUE(owner, request_key)
                );
                CREATE INDEX IF NOT EXISTS jobs_owner ON jobs(owner, created_at);
                CREATE TABLE IF NOT EXISTS sources (
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    source_id TEXT NOT NULL REFERENCES jobs(id),
                    PRIMARY KEY(job_id, source_id)
                );
                CREATE INDEX IF NOT EXISTS sources_parent ON sources(source_id);
            """)

    @contextmanager
    def connect(self, write=False):
        with closing(sqlite3.connect(self.path, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db

    @staticmethod
    def _owned(db, owner, job_id, columns=PUBLIC):
        # Набор колонок выбирает только код хранилища. Чужой ID не подтверждаем.
        row = db.execute(f"SELECT {columns} FROM jobs WHERE owner=? AND id=?", (owner, job_id)).fetchone()
        if not row:
            raise HTTPException(404, "Задание не найдено")
        return dict(row)

    def create(self, owner, kind, params, key, digest, body=None):
        with self.connect(write=True) as db:
            if key:
                old = db.execute("SELECT id,digest FROM jobs WHERE owner=? AND request_key=?", (owner,key)).fetchone()
                if old:
                    if old["digest"] != digest:
                        raise HTTPException(409, "Ключ повтора уже использован для другого запроса")
                    return self._owned(db, owner, old["id"]), False

            # Проверка источников и фиксация связей атомарны относительно DELETE.
            sources = [d["job_id"] for d in params.get("documents", [])]
            for source in sources:
                item = self._owned(db, owner, source)
                if item["kind"] != "ocr" or item["status"] != "succeeded":
                    raise HTTPException(409, "Для каждого документа нужен завершённый результат OCR")
            job_id, stamp = uuid4().hex, now()
            db.execute("""INSERT INTO jobs(id,owner,kind,status,stage,created_at,updated_at,request_key,
                          digest,params,body) VALUES(?,?,?,'queued','В очереди',?,?,?,?,?,?)""",
                       (job_id, owner, kind, stamp, stamp, key, digest, json.dumps(params, ensure_ascii=False),
                        body.read() if body is not None else None))
            db.executemany("INSERT INTO sources VALUES(?,?)", ((job_id, source) for source in sources))
            return self._owned(db, owner, job_id), True

    def pending(self):
        with self.connect(write=True) as db:
            db.execute("UPDATE jobs SET status='queued', stage='Повтор после перезапуска', updated_at=? "
                       "WHERE status='running'", (now(),))
            return [(row[0], row[1]) for row in db.execute(
                "SELECT id,kind FROM jobs WHERE status='queued' ORDER BY rowid")]

    def start(self, job_id, stage):
        with self.connect(write=True) as db:
            db.execute("UPDATE jobs SET status='running', stage=?, updated_at=? WHERE id=?", (stage, now(), job_id))
            owner, params, body = db.execute("SELECT owner,params,body FROM jobs WHERE id=?", (job_id,)).fetchone()
        return owner, json.loads(params), body

    def stage(self, job_id, label):
        with self.connect(write=True) as db:
            db.execute("UPDATE jobs SET stage=?, updated_at=? WHERE id=?", (label, now(), job_id))

    def finish(self, job_id, result=None, error=None):
        payload = json.dumps(result, ensure_ascii=False) if result is not None else None
        status, stage = ("failed", "Ошибка") if error else ("succeeded", "Готово")
        with self.connect(write=True) as db:
            db.execute("""UPDATE jobs SET status=?, stage=?, updated_at=?, error=?, result=?,
                          body=NULL, params=NULL WHERE id=?""", (status, stage, now(), error, payload, job_id))
            db.execute("DELETE FROM sources WHERE job_id=?", (job_id,))

    def status(self, owner, job_id):
        with self.connect() as db:
            return self._owned(db, owner, job_id)

    def recent(self, owner, limit, offset):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                f"SELECT {PUBLIC} FROM jobs WHERE owner=? ORDER BY rowid DESC LIMIT ? OFFSET ?", (owner,limit,offset))]

    def result(self, owner, job_id):
        with self.connect() as db:
            row = self._owned(db, owner, job_id, "status,result")
        if row["status"] != "succeeded":
            raise HTTPException(409, "Результат ещё не готов или задание завершилось ошибкой")
        return json.loads(row["result"])

    def delete(self, owner, job_id):
        with self.connect(write=True) as db:
            row = self._owned(db, owner, job_id)
            if row["status"] in ("running", "queued") or db.execute(
                    "SELECT 1 FROM sources WHERE source_id=?", (job_id,)).fetchone():
                raise HTTPException(409, "Задание ещё выполняется или используется при проверке")
            db.execute("DELETE FROM jobs WHERE id=? AND owner=?", (job_id, owner))
