from __future__ import annotations

import json
import secrets
import sys
import tempfile
from pathlib import Path

from bulonator_panel.config import PROJECT, Settings
from bulonator_panel.editorial import Audit, complete
from bulonator_panel.payload import make_input, read_json, write_json
from bulonator_panel.store import Store

sys.path.insert(0, str(PROJECT.parent / "tests"))

from caso_ejemplo import TEXTO_BOE, TEXTO_MONCLOA, URL_BOE, URL_COPIA, URL_MONCLOA, crear_caso_ejemplo

SAMPLES = {URL_BOE: TEXTO_BOE, URL_MONCLOA: TEXTO_MONCLOA, URL_COPIA: "Copia de la noticia original."}
REASON = "Revisión editorial de prueba. Corresponden la fuente, el texto y su ubicación en el documento."


def decide(case, decision="PALANTE", scope="informe"):
    audit = Audit(case, 1)
    ids = {audit.opened(url, {"texto": text})["id"] for url, text in SAMPLES.items()}
    response = audit.record(decision, REASON, scope=scope)
    ids.add(response["id"])
    (case / "03-auditoria.md").write_text("Revisión simulada. " + REASON)
    records = [
        {
            "auditoria": False,
            "diagnostico": False,
            "terminado": True,
            "agentes": ["captura", "verificador", "origen"],
        },
        {"auditoria": True, "diagnostico": False, "terminado": True, "recibos": sorted(ids)},
    ]
    (case.parent / "actividad.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    return audit, ids


def new_store(folder: Path) -> Store:
    return Store(Settings(folder / "datos", origin="https://panel.home.arpa"))


def submit(store: Store, text="Ejemplo de prueba"):
    with tempfile.TemporaryDirectory(dir=store.cfg.data) as tmp:
        return store.submit(secrets.token_hex(16), make_input(text, "", "", []), Path(tmp))


def draft(folder: Path, payload=None):
    folder.mkdir(parents=True, exist_ok=True)
    workspace = crear_caso_ejemplo(folder)
    workspace.rename(folder / "trabajo")
    case = folder / "trabajo"
    (case / "01-captura.md").write_text("Ficha interna de prueba")
    (case / "evidencias/origen.md").write_text("Origen de la variante sin identificar")
    if payload:
        capture = read_json(case / "captura.json")
        capture.update(
            mensaje=payload["text"],
            contexto=payload["context"],
            recibido=payload["received"],
            entrada=payload["url"] or "Contenido aportado",
        )
        write_json(case / "captura.json", capture)
        write_json(folder / "entrada.json", payload)
    return case


def approve(case: Path):
    audit = Audit(case, 1)
    ids = {audit.opened(url, {"texto": text})["id"] for url, text in SAMPLES.items()}
    ids.add(audit.record("PALANTE", REASON)["id"])
    (case / "03-auditoria.md").write_text("## Ronda 1 · PALANTE\n\n" + REASON)
    records = [
        {
            "auditoria": False,
            "diagnostico": False,
            "terminado": True,
            "agentes": ["captura", "origen", "verificador"],
        },
        {"auditoria": True, "diagnostico": False, "terminado": True, "recibos": list(ids)},
    ]
    (case.parent / "actividad.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    return audit, ids


def finished(store: Store, text="Privado", extra=""):
    store.toggle(True)
    key = submit(store, text)
    job = store.claim()
    case = draft(store.attempt_dir(job), job["input"])
    if extra:
        with (case / "informe.md").open("a") as out:
            out.write(extra)
    audit, ids = approve(case)
    report = complete(case, audit, ids, {})
    store.finish(job, "listo", report=report)
    return key, case
