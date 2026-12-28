"""Un solo trabajo activo. La cola persiste al cerrar el navegador y al reiniciar el Mac."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import json
import logging
import time
from pathlib import Path

from . import engine
from .config import Pause
from .continuation import required_roles, restore
from .editorial import MAX_ROUNDS, Audit, check_draft, complete, documents, read
from .payload import read_json, write_json
from .profile import create_plugin
from .recall import query
from .store import Store

log = logging.getLogger("bulonator")


@contextlib.contextmanager
def lock(data: Path):
    with (data / "trabajador.lock").open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Ya hay un trabajador en esta carpeta.") from None
        yield


def verify_research(case: Path, roles: set[str]):
    cap = read_json(case / "captura.json")
    required = required_roles(cap)
    if "multimedia" in required and not any(n.startswith("evidencias/multimedia-") for n in documents(case)):
        raise Pause("revision", "Falta el documento de análisis multimedia.")
    if not required <= roles:
        raise Pause("revision", "Faltan encargos terminados de " + ", ".join(sorted(required - roles)) + ".")
    if not check_draft(case)["informe_ok"]:
        raise Pause("revision", "Los documentos no han superado la validación. La respuesta queda bloqueada.")


async def investigate(store: Store, job: dict):
    cfg = store.cfg
    attempt = store.attempt_dir(job)
    attempt.mkdir(mode=0o700)
    case = attempt / "trabajo"
    case.mkdir(mode=0o700)
    write_json(attempt / "entrada.json", job["input"])

    def update(phase: str, version=None):
        store.progress(job, phase, version)

    store.engine(await engine.session(cfg, case))
    update("Preparando los archivos" if job["input"]["files"] else "Leyendo el contenido")
    await engine.prepare(cfg, attempt)
    if job["attempt"] == 1 and not job["input"].get("previous") and (case / "captura.json").is_file():
        update("Buscando en tus verificaciones")
        if await store.has_match(job, query(case)):
            raise Pause("coincidencia", "Hay una comprobación anterior que podría servirte.")
    resume = job.get("resume")
    if resume:
        update("Recuperando la investigación anterior")
        restore(resume, store.resume_dir(job), case)
    create_plugin(attempt)
    update("Comprobando las herramientas")
    for number in (0, 1):
        await engine.invoke(cfg, attempt, number, probe=True)
    if resume:
        update("Resolviendo lo pendiente")
    stream = await engine.invoke(cfg, attempt, fix=bool(resume), update=update)
    roles = set(stream.roles)
    if resume:
        roles.update(resume["roles"])
    models = {"continuacion" if resume else "investigacion": stream.model}
    for number in range(1, MAX_ROUNDS + 1):
        if (attempt / "pregunta.json").is_file():
            raise Pause("contexto", read_json(attempt / "pregunta.json")["pregunta"])
        update("Verificando las evidencias")
        verify_research(case, roles)
        audit = Audit(case, number)
        update("Comprobando la conclusión")
        review = await engine.invoke(cfg, attempt, number, update=update)
        models[f"auditoria_{number}"] = review.model
        decision = audit.verify(review.receipts, seen=review.images)
        with (case / "03-auditoria.md").open("a", encoding="utf-8") as file:
            scope = " · Solo informe" if decision.get("alcance") == "informe" else ""
            file.write(f"\n## Ronda {number} · {decision['dictamen']}{scope}\n\n{decision['motivo']}\n")
        if decision["dictamen"] == "PALANTE":
            update("Comprobando la versión final")
            return complete(case, audit, review.receipts, models, seen=review.images)
        if number < MAX_ROUNDS:
            update("Revisando los datos del informe")
            fixed = await engine.invoke(cfg, attempt, fix=True, update=update)
            models[f"correccion_{number}"] = fixed.model
            roles.update(fixed.roles)
    raise Pause("revision", "El informe no superó la revisión final. Puedes volver a comprobarlo.")


async def process(store: Store, job: dict):
    task = asyncio.create_task(investigate(store, job))
    state, detail, result = "interrumpido", "El servicio se ha detenido. Puedes iniciar otro intento.", None
    try:
        async with asyncio.timeout(store.cfg.timeout):
            while not task.done():
                await asyncio.wait([task], timeout=0.6)
                if store.get(job["id"])["state"] == "cancelando":
                    raise Pause("cancelado", "")
            result = task.result()
            state, detail = "listo", ""
    except Pause as pause:
        if pause.state == "sesion":
            store.engine("Revisar sesión")
        state, detail = pause.state, pause.message
    except TimeoutError:
        detail = "Se ha alcanzado el tiempo máximo del caso. Puedes reintentarlo."
    except Exception as exc:  # noqa: BLE001 - aislar el fallo del caso sin guardar datos privados
        log.error("Fallo del intento (%s)", type(exc).__name__)
        state, detail = "error", "Se ha interrumpido la verificación. El intento anterior se ha conservado."
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        store.finish(job, state, detail, report=result)


async def work(store: Store):
    store.recover()
    try:
        store.engine(await engine.session(store.cfg, store.cfg.data))
    except Pause:
        store.engine("Revisar sesión")
    next_cleanup = 0
    while True:
        try:
            if time.monotonic() >= next_cleanup:
                await asyncio.to_thread(store.expire)
                next_cleanup = time.monotonic() + 1800
            job = store.claim()
            if job:
                await process(store, job)
            else:
                await asyncio.sleep(1.2)
        except Exception as exc:  # noqa: BLE001 - mantener disponible la cola y excluir el contenido del registro
            log.error("Incidencia en la cola (%s)", type(exc).__name__)
            await asyncio.sleep(5)


def activity(attempt: Path) -> list:
    """Solo métricas operativas, para diagnóstico por el propietario."""
    return [json.loads(line) for line in read(attempt, "actividad.jsonl").splitlines() if line.strip()]
