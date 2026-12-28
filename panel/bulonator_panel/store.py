"""Cola SQLite durable, con una única investigación activa y sesiones revocables."""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import shutil
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from .config import ACTIVE, DAY, MAX_CASES, WAITING, Settings
from .continuation import plan
from .recall import related


class Conflict(Exception):
    pass


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def now() -> int:
    return int(time.time())


SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY, created INTEGER NOT NULL, updated INTEGER NOT NULL,
    request_id TEXT UNIQUE NOT NULL, state TEXT NOT NULL, phase TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '', attempt INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL, kind TEXT NOT NULL, input TEXT NOT NULL,
    verdict TEXT, expires INTEGER NOT NULL, media_expired INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS queue ON cases (state, created);
CREATE TABLE IF NOT EXISTS attempts (
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    number INTEGER NOT NULL, started INTEGER NOT NULL, ended INTEGER,
    state TEXT NOT NULL, version TEXT, report TEXT,
    PRIMARY KEY (case_id, number)
);
CREATE TABLE IF NOT EXISTS followups (
    case_id TEXT PRIMARY KEY REFERENCES cases(id) ON DELETE CASCADE,
    parent_id TEXT NOT NULL, parent_attempt INTEGER NOT NULL,
    FOREIGN KEY(parent_id,parent_attempt) REFERENCES attempts(case_id,number) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS replies ON followups(parent_id, parent_attempt);
CREATE TABLE IF NOT EXISTS continuations (
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    number INTEGER NOT NULL, origin INTEGER NOT NULL, seed TEXT NOT NULL,
    PRIMARY KEY (case_id, number),
    FOREIGN KEY(case_id,origin) REFERENCES attempts(case_id,number) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS prefs (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY, kind TEXT NOT NULL, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shares (
    id TEXT PRIMARY KEY, case_id TEXT NOT NULL UNIQUE REFERENCES cases(id) ON DELETE CASCADE,
    number INTEGER NOT NULL, created INTEGER NOT NULL, title TEXT NOT NULL,
    verdict TEXT NOT NULL, content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY, created INTEGER NOT NULL, expires INTEGER NOT NULL,
    request_id TEXT UNIQUE NOT NULL, input TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0
);
"""


class Store:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.files = cfg.data / "casos"
        self.files.mkdir(mode=0o700, exist_ok=True)
        self.inbox = cfg.data / "propuestas"
        self.inbox.mkdir(mode=0o700, exist_ok=True)
        self.db = cfg.data / "panel.sqlite3"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.db, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    def folder(self, key: str) -> Path:
        if len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
            raise KeyError(key)
        return self.files / key

    async def has_match(self, job: dict, lookup: dict) -> bool:
        return bool(await asyncio.to_thread(related, self, job["id"], lookup))

    def attempt_dir(self, job: dict) -> Path:
        return self.folder(job["id"]) / f"intento-{job['attempt']}"

    def resume_dir(self, job: dict) -> Path:
        return self.attempt_dir({**job, "attempt": job["resume"]["origin"]}) / "trabajo"

    def _plan(self, db, job):
        if (
            job["state"] not in ("listo", "revision")
            or job["expires"] <= now()
            or job["input"]["files"]
            and (job["media_expired"] or job["created"] + 7 * DAY <= now())
        ):
            return None
        previous = db.execute(
            "SELECT seed FROM continuations WHERE case_id=? AND number=?", (job["id"], job["attempt"])
        ).fetchone()
        return plan(
            self.attempt_dir(job),
            job["input"],
            job["state"],
            inherited=json.loads(previous[0])["roles"] if previous else (),
        )

    def resumable(self, job):
        with self.connect() as db:
            return self._plan(db, job) is not None

    @staticmethod
    def _pref(db, name: str, default=""):
        row = db.execute("SELECT value FROM prefs WHERE name=?", (name,)).fetchone()
        return row[0] if row else default

    @staticmethod
    def _set(db, name: str, value: str):
        db.execute("INSERT OR REPLACE INTO prefs VALUES (?,?)", (name, value))

    def status(self):
        with self.connect() as db:
            ok = self._pref(db, "confirmado") == self.cfg.plan
            return {
                "confirmed": ok,
                "pause": self._pref(db, "pausa") if ok else "confirmacion",
                "notice": self._pref(db, "aviso")
                if ok
                else "Confirma que los créditos de uso están desactivados.",
                "engine": self._pref(db, "motor", "Por comprobar"),
            }

    def engine(self, label: str):
        with self.connect(True) as db:
            self._set(db, "motor", label)

    def heartbeat(self, status: dict | None):
        with self.connect(True) as db:
            if status:
                stamp = now()
                if self._pref(db, "motor") != status["engine"]:
                    self._set(db, "motor", status["engine"])
                self._set(
                    db,
                    "trabajador",
                    json.dumps(
                        {"seen": stamp, "audio": bool(status["audio"]), "browser": bool(status["browser"])}
                    ),
                )
            else:
                self._set(db, "trabajador", "{}")

    def presence(self) -> dict:
        with self.connect() as db:
            status = json.loads(self._pref(db, "trabajador", "{}"))
            return {
                "online": now() - status.get("seen", 0) <= 45,
                "audio": status.get("audio", False),
                "browser": status.get("browser", False),
            }

    def toggle(self, enabled: bool):
        with self.connect(True) as db:
            if not enabled:
                db.execute("UPDATE cases SET state='cancelando' WHERE state='trabajando'")
            self._set(db, "confirmado", self.cfg.plan if enabled else "")
            self._set(db, "pausa", "")
            self._set(db, "aviso", "")

    def resume(self):
        with self.connect(True) as db:
            if self._pref(db, "confirmado") != self.cfg.plan:
                raise Conflict("Falta confirmar el ajuste de créditos.")
            self._set(db, "pausa", "")
            self._set(db, "aviso", "")
            db.execute(
                "UPDATE cases SET state='cola',phase='En cola',detail='',updated=? "
                "WHERE state IN ('sesion','cuota','permisos','confirmacion')",
                (now(),),
            )

    def submit(
        self, request_id: str, payload: dict, staging: Path, *, parent: tuple[str, int] | None = None
    ) -> str:
        """Recibe una carpeta ya validada. Un reenvío del mismo formulario es idempotente."""
        key = secrets.token_hex(16)
        title = payload["text"] or payload["url"] or payload["context"] or payload["kind"]
        title = " ".join(title.split())[:130]
        with self.connect(True) as db:
            existing = db.execute(
                "SELECT c.id,f.parent_id,f.parent_attempt FROM cases c LEFT JOIN followups f "
                "ON c.id=f.case_id WHERE c.request_id=?",
                (request_id,),
            ).fetchone()
            if existing:
                if existing[1:] != (parent or (None, None)):
                    raise Conflict("El envío ya pertenece a otro caso.")
                return existing[0]
            if (
                parent
                and not db.execute(
                    "SELECT 1 FROM cases WHERE id=? AND attempt=? AND state='listo' AND expires>?",
                    (*parent, now()),
                ).fetchone()
            ):
                raise Conflict("El caso original ha cambiado. Abre su última versión.")
            if (
                db.execute("SELECT count(*) FROM cases WHERE state IN ('cola','trabajando')").fetchone()[0]
                >= MAX_CASES
            ):
                raise Conflict("La cola está llena. Termina o cancela algún caso antes de añadir otro.")
            stamp = now()
            db.execute(
                "INSERT INTO cases(id,created,updated,request_id,state,phase,title,kind,input,expires) "
                "VALUES(?,?,?,?,'cola','En cola',?,?,?,?)",
                (
                    key,
                    stamp,
                    stamp,
                    request_id,
                    title,
                    payload["kind"],
                    json.dumps(payload, ensure_ascii=False),
                    stamp + 30 * DAY,
                ),
            )
            if parent:
                db.execute("INSERT INTO followups VALUES(?,?,?)", (key, *parent))
            target = self.folder(key)
            target.mkdir(mode=0o700)
            staging.rename(target / "entrada")
        return key

    def thread(self, key: str, number: int) -> dict:
        """La respuesta conserva un extracto. Borrar el original elimina únicamente el vínculo."""
        with self.connect() as db:
            parent = db.execute(
                "SELECT parent_id AS id,parent_attempt AS attempt FROM followups WHERE case_id=?", (key,)
            ).fetchone()
            replies = db.execute(
                "SELECT c.id,c.title,c.state,c.phase,c.created,c.verdict FROM cases c "
                "JOIN followups f ON f.case_id=c.id WHERE f.parent_id=? AND f.parent_attempt=? "
                "ORDER BY c.created DESC,c.rowid DESC",
                (key, number),
            )
            return {"parent": dict(parent) if parent else None, "replies": [dict(r) for r in replies]}

    def list(self) -> list:
        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,created,updated,title,state,phase,kind,verdict,attempt FROM cases "
                    "ORDER BY created DESC,rowid DESC"
                )
            ]

    def get(self, key: str, *, history=False) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT * FROM cases WHERE id=?", (key,)).fetchone()
            if not row:
                raise KeyError(key)
            job = dict(row)
            job["input"] = json.loads(job["input"])
            job.pop("request_id")
            if history:
                job["history"] = [
                    dict(r)
                    for r in db.execute(
                        "SELECT a.number,started,ended,state,version,c.origin AS resumed_from FROM attempts a "
                        "LEFT JOIN continuations c ON a.case_id=c.case_id AND a.number=c.number "
                        "WHERE a.case_id=? ORDER BY a.number DESC",
                        (key,),
                    )
                ]
            return job

    def report(self, key: str, number: int) -> dict | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT report FROM attempts WHERE case_id=? AND number=?", (key, number)
            ).fetchone()
            return json.loads(row[0]) if row and row[0] else None

    def claim(self):
        with self.connect(True) as db:
            if self._pref(db, "confirmado") != self.cfg.plan or self._pref(db, "pausa"):
                return None
            if db.execute("SELECT 1 FROM cases WHERE state IN ('trabajando','cancelando')").fetchone():
                return None
            row = db.execute(
                "SELECT id,attempt FROM cases WHERE state='cola' ORDER BY created,rowid LIMIT 1"
            ).fetchone()
            if not row:
                return None
            stamp = now()
            db.execute(
                "UPDATE cases SET state='trabajando',phase='Comprobando la sesión',attempt=attempt+1,"
                "updated=?,detail='',verdict=NULL WHERE id=?",
                (stamp, row[0]),
            )
            db.execute(
                "INSERT INTO attempts(case_id,number,started,state) VALUES(?,?,?,'trabajando')",
                (row[0], row[1] + 1, stamp),
            )
            continued = db.execute(
                "SELECT origin,seed FROM continuations WHERE case_id=? AND number=?", (row[0], row[1] + 1)
            ).fetchone()
        job = self.get(row[0])
        if continued:
            job["resume"] = {**json.loads(continued["seed"]), "origin": continued["origin"]}
        return job

    def progress(self, job: dict, phase: str, version=None):
        with self.connect(True) as db:
            db.execute(
                "UPDATE cases SET phase=?,updated=? WHERE id=? AND attempt=? AND state='trabajando'",
                (phase, now(), job["id"], job["attempt"]),
            )
            if version:
                db.execute(
                    "UPDATE attempts SET version=? WHERE case_id=? AND number=?",
                    (version, job["id"], job["attempt"]),
                )

    def finish(self, job: dict, state: str, detail="", report=None):
        key, num = job["id"], job["attempt"]
        with self.connect(True) as db:
            row = db.execute("SELECT state FROM cases WHERE id=? AND attempt=?", (key, num)).fetchone()
            if not row or row[0] not in ACTIVE:
                return
            if row[0] == "cancelando":
                state, detail, report = "cancelado", "", None
            if state in WAITING:
                self._set(db, "pausa", state)
                self._set(db, "aviso", detail)
            title = report.get("titular") if report else None
            grade = report.get("calificacion") if report and state == "listo" else None
            db.execute(
                "UPDATE attempts SET state=?,ended=?,report=? WHERE case_id=? AND number=?",
                (state, now(), json.dumps(report, ensure_ascii=False) if report else None, key, num),
            )
            db.execute(
                "UPDATE cases SET state=?,phase='',detail=?,verdict=?,title=COALESCE(?,title),updated=? "
                "WHERE id=?",
                (state, detail, grade, title, now(), key),
            )

    def recover(self):
        with self.connect(True) as db:
            db.execute(
                "UPDATE cases SET state='interrumpido',phase='',detail=?,updated=? "
                "WHERE state IN ('trabajando','cancelando')",
                ("La ejecución se interrumpió. Puedes iniciar un nuevo intento.", now()),
            )
            db.execute("UPDATE attempts SET state='interrumpido',ended=? WHERE ended IS NULL", (now(),))

    def cancel(self, key: str):
        with self.connect(True) as db:
            count = db.execute(
                "UPDATE cases SET state=CASE WHEN state='trabajando' THEN 'cancelando' "
                "ELSE 'cancelado' END, phase='',detail='',updated=? WHERE id=? "
                "AND state IN ('cola','trabajando','cuota','sesion','permisos','confirmacion')",
                (now(), key),
            ).rowcount
            if not count:
                raise Conflict("El caso ya no está en curso.")

    def retry(self, key: str, context: str | None = None, original: str = "", *, resume_from=None):
        with self.connect(True) as db:
            row = db.execute("SELECT * FROM cases WHERE id=?", (key,)).fetchone()
            if not row:
                raise KeyError(key)
            if row["state"] in (*ACTIVE, "cola") or row["expires"] <= now():
                raise Conflict("El caso sigue en curso.")
            if (
                db.execute("SELECT count(*) FROM cases WHERE state IN ('cola','trabajando')").fetchone()[0]
                >= MAX_CASES
            ):
                raise Conflict("La cola está llena.")
            payload = json.loads(row["input"])
            if (row["media_expired"] or row["created"] + 7 * DAY <= now()) and payload["files"]:
                raise Conflict("Los adjuntos han caducado. Vuelve a enviarlos en un caso nuevo.")
            number = row["attempt"] + 1
            db.execute("DELETE FROM continuations WHERE case_id=? AND number=?", (key, number))
            if resume_from is not None:
                if resume_from != row["attempt"] or context is not None or original:
                    raise Conflict("La entrada o la versión ha cambiado. Abre el caso actual.")
                seed = self._plan(db, {**dict(row), "input": payload})
                if not seed:
                    raise Conflict("No hay una corrección pendiente verificable. Inicia otro intento.")
                db.execute(
                    "INSERT INTO continuations VALUES(?,?,?,?)", (key, number, resume_from, json.dumps(seed))
                )
            if original:
                if row["state"] != "contexto" or payload["text"]:
                    raise Conflict("Para comprobar otra leyenda, abre un caso nuevo.")
                payload["text"] = original
            if context is not None:
                payload["context"] = context
            db.execute("DELETE FROM shares WHERE case_id=?", (key,))
            db.execute(
                "UPDATE cases SET state='cola',phase='En cola',detail='',updated=?,input=?,verdict=NULL "
                "WHERE id=?",
                (now(), json.dumps(payload, ensure_ascii=False), key),
            )

    def delete(self, key: str):
        with self.connect(True) as db:
            row = db.execute("SELECT state FROM cases WHERE id=?", (key,)).fetchone()
            if not row:
                raise KeyError(key)
            if row[0] in ACTIVE:
                raise Conflict("Primero cancela la investigación.")
            shutil.rmtree(self.folder(key))
            db.execute("DELETE FROM cases WHERE id=?", (key,))

    def expire(self):
        stamp = now()
        with self.connect(True) as db:
            db.execute("DELETE FROM sessions WHERE expires<=?", (stamp,))
            for item in db.execute("SELECT id FROM proposals WHERE expires<=?", (stamp,)).fetchall():
                folder = self.inbox / item[0]
                if folder.exists():
                    shutil.rmtree(folder)
            db.execute("DELETE FROM proposals WHERE expires<=?", (stamp,))
            rows = db.execute(
                "SELECT id,expires,created,media_expired,input FROM cases "
                "WHERE state NOT IN ('trabajando','cancelando')"
            ).fetchall()
            for row in rows:
                path = self.folder(row["id"])
                if row["expires"] <= stamp:
                    if path.exists():
                        shutil.rmtree(path)
                    db.execute("DELETE FROM cases WHERE id=?", (row["id"],))
                elif row["created"] + 7 * DAY <= stamp:
                    # Un nuevo intento con una URL puede crear otra captura tras la primera limpieza.
                    for part in [
                        path / "entrada",
                        *path.glob("intento-*/trabajo/media"),
                        *path.glob("intento-*/trabajo/captura_raw"),
                    ]:
                        if part.exists():
                            shutil.rmtree(part)
                    if row["media_expired"]:
                        continue
                    db.execute("UPDATE cases SET media_expired=1 WHERE id=?", (row["id"],))
                    if json.loads(row["input"])["files"]:
                        db.execute(
                            "UPDATE cases SET state='error',detail='Los adjuntos han caducado.',phase='' "
                            "WHERE id=? AND state IN ('cola','sesion','cuota','permisos','confirmacion')",
                            (row["id"],),
                        )

    def new_code(self):
        code = f"{secrets.randbelow(10**8):08d}"
        with self.connect(True) as db:
            db.execute("DELETE FROM sessions WHERE kind='codigo'")
            db.execute("INSERT INTO sessions VALUES(?,'codigo',?)", (digest(code), now() + 300))
            self._set(db, "fallos", "0")
        return code

    def pair(self, code: str) -> str | None:
        with self.connect(True) as db:
            left = 5 - int(self._pref(db, "fallos", "0"))
            if left <= 0:
                return None
            matched = db.execute(
                "DELETE FROM sessions WHERE token=? AND kind='codigo' AND expires>?", (digest(code), now())
            ).rowcount
            if not matched:
                self._set(db, "fallos", str(6 - left))
                return None
            token = secrets.token_urlsafe(32)
            db.execute("INSERT INTO sessions VALUES(?,'dispositivo',?)", (digest(token), now() + 30 * DAY))
            return token

    def paired(self, token: str) -> bool:
        with self.connect() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM sessions WHERE token=? AND kind='dispositivo' AND expires>?",
                    (digest(token), now()),
                ).fetchone()
            )

    def revoke(self, token: str | None = None):
        with self.connect(True) as db:
            if token:
                db.execute("DELETE FROM sessions WHERE token=?", (digest(token),))
            else:
                db.execute("DELETE FROM sessions")

    def share(self, key: str, number: int, content: dict) -> str:
        """Una instantánea explícita del informe, sin referencia pública a la entrada o el historial."""
        with self.connect(True) as db:
            row = db.execute("SELECT state,attempt,title,verdict FROM cases WHERE id=?", (key,)).fetchone()
            if not row or row[0] != "listo" or row[1] != number:
                raise Conflict("Este informe ya no es la versión actual.")
            existing = db.execute("SELECT id FROM shares WHERE case_id=?", (key,)).fetchone()
            if existing:
                return existing[0]
            sid = secrets.token_hex(16)
            db.execute(
                "INSERT INTO shares VALUES(?,?,?,?,?,?,?)",
                (sid, key, number, now(), row[2], row[3], json.dumps(content, ensure_ascii=False)),
            )
            return sid

    def unshare(self, key: str):
        with self.connect(True) as db:
            db.execute("DELETE FROM shares WHERE case_id=?", (key,))

    def shares(self, owner=False):
        cols = "id,title,verdict,created" + (",case_id" if owner else "")
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT " + cols + " FROM shares ORDER BY created DESC")]

    def shared(self, sid: str):
        with self.connect() as db:
            row = db.execute("SELECT content FROM shares WHERE id=?", (sid,)).fetchone()
            if not row:
                raise KeyError(sid)
            return json.loads(row[0])

    def suggest(self, request_id: str, payload: dict, staging: Path):
        """No hay clave foránea, promoción ni disparador que conecte propuestas con la cola."""
        with self.connect(True) as db:
            row = db.execute("SELECT id FROM proposals WHERE request_id=?", (request_id,)).fetchone()
            if row:
                return row[0]
            if db.execute("SELECT count(*) FROM proposals").fetchone()[0] >= 15:
                raise Conflict("La bandeja de propuestas está llena. Borra alguna propuesta antigua.")
            key = secrets.token_hex(16)
            db.execute(
                "INSERT INTO proposals VALUES(?,?,?,?,?,0)",
                (key, now(), now() + 7 * DAY, request_id, json.dumps(payload, ensure_ascii=False)),
            )
            staging.rename(self.inbox / key)
        return key

    def suggestions(self):
        with self.connect() as db:
            rows = db.execute(
                "SELECT id,created,expires,input,seen FROM proposals WHERE expires>? "
                "ORDER BY created DESC,rowid DESC",
                (now(),),
            )
            return [{**dict(row), "input": json.loads(row["input"])} for row in rows]

    def mark(self, key: str, remove=False):
        with self.connect(True) as db:
            if not db.execute("SELECT 1 FROM proposals WHERE id=?", (key,)).fetchone():
                raise KeyError(key)
            if remove:
                shutil.rmtree(self.inbox / key)
                db.execute("DELETE FROM proposals WHERE id=?", (key,))
            else:
                db.execute("UPDATE proposals SET seen=1 WHERE id=?", (key,))
