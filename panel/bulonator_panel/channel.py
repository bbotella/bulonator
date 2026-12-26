"""Extremo del canal de trabajo en el servidor. Solo se ejecuta mediante docker exec -i."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import select
import shutil
import signal
import sys
import time
from pathlib import Path

from .config import FINISHED, WAITING, Pause
from .editorial import Audit, complete, documents, read
from .hub import settings
from .payload import read_json, write_json
from .store import Store
from .wire import BLOCK, MAX_LINE, VERSION, encode, validate


def validate_delivery(attempt: Path, payload: dict):
    case = attempt / "trabajo"
    cap = read_json(case / "captura.json")
    if (
        cap["mensaje"] != payload["text"]
        or cap["contexto"] != payload["context"]
        or cap.get("verificacion_anterior") != payload.get("previous")
        or cap["recibido"] != payload["received"]
        or cap["entrada"] != (payload["url"] or "Contenido aportado")
    ):
        raise ValueError("La entrega no corresponde al caso.")
    received = read_json(case / "resultado.json")
    records = [json.loads(line) for line in read(attempt, "actividad.jsonl").splitlines()]
    steps = [e for e in records if not e["diagnostico"]]
    rounds = received["auditoria"]["rondas"]
    audit = Audit(case, rounds)
    if len(steps) != rounds * 2 or not all(
        e["terminado"] and e["auditoria"] == bool(i % 2) for i, e in enumerate(steps)
    ):
        raise ValueError("Secuencia de investigación incompleta.")
    roles = {"captura", "verificador", "origen"}
    if any(m["tipo"] in ("Vídeo", "Imagen", "Audio") for m in cap["media"]):
        roles.add("multimedia")
        if not any(n.startswith("evidencias/multimedia-") for n in documents(case)):
            raise ValueError("Falta el documento multimedia.")
    if not roles <= set(steps[0]["agentes"]) or not read(case, "03-auditoria.md"):
        raise ValueError("Faltan encargos.")
    result = complete(case, audit, set(steps[-1]["recibos"]), received["modelos"], delivered=True)
    if received != read_json(case / "resultado.json"):
        raise ValueError("El resultado recibido no coincide con los documentos.")
    return result


def receive(stream, attempt: Path, entries: dict):
    validate(entries)
    for name, size in entries.items():
        path = attempt / name
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with path.open("xb") as file:
            while size:
                part = stream.read(min(size, BLOCK))
                if not part:
                    raise EOFError()
                file.write(part)
                size -= len(part)


def transact(store: Store, reader, writer):
    job = None
    last = -100
    store.recover()
    writer.write(encode({"version": VERSION, "plan": store.cfg.plan}))
    writer.flush()
    try:
        while select.select([reader], [], [], 55)[0]:
            line = reader.readline(MAX_LINE + 1)
            if not line:
                return
            if len(line) > MAX_LINE or not line.endswith(b"\n"):
                raise ValueError("Trama de control inválida.")
            message = json.loads(line)
            status = message["worker"]
            if time.monotonic() - last >= 12 or message["op"] == "finish":
                store.heartbeat(status)
                last = time.monotonic()
            if message["op"] == "claim" and job is None:
                job = store.claim()
                if job:
                    attempt = store.attempt_dir(job)
                    attempt.mkdir(mode=0o700)
                    write_json(attempt / "entrada.json", job["input"])
                    info = {k: job[k] for k in ("id", "attempt", "input")}
                    writer.write(encode({"job": info}))
                    for item in info["input"]["files"]:
                        path = store.folder(job["id"]) / "entrada" / item["name"]
                        if path.stat().st_size != item["size"]:
                            raise ValueError("Archivo incompleto.")
                        with path.open("rb") as file:
                            shutil.copyfileobj(file, writer, BLOCK)
                else:
                    writer.write(encode({"job": None}))
            elif job and message.get("id") == job["id"] and message.get("attempt") == job["attempt"]:
                if message["op"] == "tick":
                    if message.get("phase"):
                        store.progress(job, message["phase"][:110], message.get("version"))
                    writer.write(encode({"state": store.get(job["id"])["state"]}))
                elif message["op"] == "finish":
                    if message["state"] not in FINISHED + WAITING:
                        raise ValueError("Estado no reconocido.")
                    state, detail = message["state"], message["detail"][:600]
                    signal.alarm(180)
                    receive(reader, attempt, message["files"])
                    signal.alarm(0)
                    report = None
                    if state == "listo":
                        try:
                            report = validate_delivery(attempt, job["input"])
                        except (ValueError, KeyError, TypeError, OSError, IndexError, Pause):
                            state, detail = "revision", "No se pudo confirmar la entrega completa al servidor."
                    store.finish(job, state, detail, report)
                    writer.write(encode({"finished": store.get(job["id"])["state"]}))
                    job = None
                else:
                    raise ValueError("Operación desconocida.")
            else:
                raise ValueError("No corresponde al intento activo.")
            writer.flush()
    finally:
        if job:
            store.finish(job, "interrumpido", "Se ha perdido el enlace con el Mac. Puedes repetir el intento.")
        store.heartbeat(None)


def channel(store: Store):
    with (store.cfg.data / "trabajador.lock").open("a") as lockfile:
        fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def timeout(signum, frame):
            raise TimeoutError()

        signal.signal(signal.SIGALRM, timeout)
        with contextlib.suppress(EOFError, BrokenPipeError, TimeoutError):
            transact(store, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    os.umask(0o077)
    channel(Store(settings()))
