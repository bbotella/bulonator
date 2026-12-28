"""Vistas mínimas para el cliente. No se sirve el árbol de trabajo del modelo."""

from __future__ import annotations

import hashlib
import re
from itertools import pairwise
from pathlib import Path

from bulonator.nucleo.documentos import sin_comentarios
from markdown_it import MarkdownIt

from .answers import variants
from .config import DAY
from .editorial import MAX_ROUNDS, approved_decision, fingerprint, read
from .evidence import audited_evidence, rank_proofs
from .inspection import contrasts, inspection
from .network import check_url
from .payload import read_json
from .recall import query, related
from .store import Conflict, Store, now


def render(markdown: str, links=()) -> str:
    md = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table").disable("image")

    def link(tokens, idx, options, env):
        token = tokens[idx]
        href = token.attrGet("href")
        if href not in links:
            token.attrs = {}
        else:
            token.attrSet("target", "_blank")
            token.attrSet("rel", "noopener noreferrer nofollow")
        return md.renderer.renderToken(tokens, idx, options, env)

    md.renderer.rules["link_open"] = link
    return md.render(sin_comentarios(markdown))


def publication(result: dict, case: Path) -> dict:
    public = {
        key: result[key]
        for key in (
            "calificacion",
            "confianza",
            "fecha",
            "titular",
            "resumen",
            "limitaciones",
            "afirmaciones",
            "multimedia",
            "compartible",
        )
    }
    opened = {check_url(p["url"]): p["fecha"] for p in result["aperturas"]}
    public["fuentes"] = []
    for source in result["fuentes"]:
        url = source["url"]
        if url and url.split("#")[0] in opened:
            public["fuentes"].append(
                {
                    "n": source["n"],
                    "url": url,
                    "tipo": source.get("tipo"),
                    "referencia": source["referencia"],
                    "abierta": opened[url.split("#")[0]],
                }
            )
    public["informe"] = render(read(case, "informe.md"), links=opened)
    if result["auditoria"].get("alcance") == "informe":
        public.update(compartible=False, solo_informe=True)
    elif public["compartible"]:
        public["respuesta"] = result["publicaciones"]["mensajeria"]
        public["respuestas"] = variants(result, read(case, "publicacion.md"))
    return public


def verified(store: Store, job: dict, number: int, *, evidence: dict | None = None):
    result = store.report(job["id"], number)
    if not result:
        return None
    attempt = store.attempt_dir({**job, "attempt": number})
    case = attempt / "trabajo"
    try:
        current = approved_decision(case, result)
        report = publication(result, case)
        if evidence is not None:
            evidence.update(audited_evidence(case, result, current))
            rank_proofs(report, evidence)
        return report
    except (OSError, KeyError, TypeError, ValueError):
        raise Conflict("Los documentos han cambiado o faltan. La entrega está bloqueada.") from None


def current_report(store: Store, key: str, number: int) -> tuple[dict, dict]:
    job = store.get(key)
    if job["state"] != "listo" or job["attempt"] != number:
        raise Conflict("Abre el último informe aprobado del caso.")
    evidence = {}
    report = verified(store, job, number, evidence=evidence)
    if not report or report.get("solo_informe"):
        raise Conflict("Falta el informe aprobado.")
    return report, evidence


def _previews(case: Path, job: dict, capture: dict) -> dict:
    if job["media_expired"] or job["created"] + 7 * DAY <= now():
        return {}
    ids = {"web": capture.get("vista_web")}
    ids.update({m["id"]: m.get("vista") for m in capture.get("media", []) if m.get("id")})
    for pair in contrasts(case):
        ids.update({code: info["sha256"] for code, info in pair["vistas"].items()})
    return {
        label: digest
        for label, digest in ids.items()
        if digest
        and re.fullmatch(r"web|[ABM][1-6]", label)
        and (case / "media" / f"vista-{label}.jpg").is_file()
    }


def preview(store: Store, key: str, number: int, label: str) -> bytes:
    job = store.get(key)
    if not verified(store, job, number):
        raise KeyError(key)
    case = store.attempt_dir({**job, "attempt": number}) / "trabajo"
    digest = _previews(case, job, read_json(case / "captura.json"))[label]
    path = case / "media" / f"vista-{label}.jpg"
    with path.open("rb") as file:
        data = file.read(2 * 1024 * 1024 + 1)
    if (
        len(data) > 2 * 1024 * 1024
        or not data.startswith(b"\xff\xd8\xff")
        or hashlib.sha256(data).hexdigest() != digest
    ):
        raise Conflict("La vista previa ha cambiado.")
    return data


def _correction_topic(reason: str) -> str:
    """Solo interpreta el título de la primera corrección obligatoria, nunca el borrador."""
    topics = {
        "fecha límite": "deadline",
        "fecha de corte": "deadline",
        "fecha": "date",
        "cifra": "figure",
        "fuente": "source",
        "cita textual": "quote",
        "alcance": "scope",
    }
    lines = [line.strip(" \t#*").casefold() for line in reason.splitlines() if line.strip()]
    for title, item in pairwise(lines):
        if title.rstrip(":") != "correcciones obligatorias":
            continue
        first = re.match(r"^(?:1[.)]|-)\s+\**(.+)", item)
        if first:
            heading = re.split(r"[:.(*·—–]", first[1], maxsplit=1)[0].strip()
            for label, code in topics.items():
                if heading == label or heading.startswith((label + " de ", label + " del ")):
                    return code
        break
    return "correction"


def _review_reason(attempt: Path) -> str:
    """Explica un cierre sin informe sin publicar una conclusión del borrador."""
    try:
        decision = read_json(attempt / f"auditoria-{MAX_ROUNDS}" / "dictamen.json")
        if decision["ronda"] == MAX_ROUNDS and decision["borrador"] == fingerprint(attempt / "trabajo"):
            if decision["dictamen"] == "CAMBIOS":
                reason = decision.get("motivo")
                return _correction_topic(reason) if isinstance(reason, str) else "correction"
            if decision["dictamen"] == "VETO":
                return "rejected"
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return ""


def detail(store: Store, key: str, number: int | None):
    job = store.get(key, history=True)
    explicit = number is not None
    number = number if number is not None else job["attempt"]
    if number != job["attempt"] and not any(h["number"] == number for h in job["history"]):
        raise KeyError(key)
    job["viewing"] = number
    job["thread"] = store.thread(key, number)
    if number:
        attempt = store.attempt_dir({**job, "attempt": number})
        case = attempt / "trabajo"
        if number != job["attempt"] and (attempt / "entrada.json").is_file():
            job["input"] = read_json(attempt / "entrada.json")
        if (case / "captura.json").is_file():
            capture = read_json(case / "captura.json")
            job["extracts"] = [
                {
                    k: m[k]
                    for k in (
                        "id",
                        "tipo",
                        "transcripcion_automatica",
                        "limitacion",
                        "duracion_s",
                        "resolucion",
                    )
                    if k in m
                }
                for m in capture.get("media", [])
            ]
        state = next((h["state"] for h in job["history"] if h["number"] == number), None)
        # Hasta que el Mac recoge la tarea, el número sigue siendo el del último intento.
        job["historical"] = bool(explicit and state and state != job["state"])
        if state == "coincidencia" and (case / "captura.json").is_file():
            media = not job["media_expired"] and now() < job["created"] + 7 * DAY
            job["matches"] = related(store, key, query(case, include_media=media))
        if state == "revision":
            job["review_reason"] = _review_reason(attempt)
        if number == job["attempt"] and state in ("revision", "listo") and state == job["state"]:
            job["can_resume"] = store.resumable(job)
            if state == "revision" and job["can_resume"] and not job["review_reason"]:
                job["review_reason"] = "correction"
        if (case / "03-auditoria.md").is_file():
            job["audit"] = render(read(case, "03-auditoria.md"))
        job["evidence"] = {}
        job["report"] = verified(store, job, number, evidence=job["evidence"])
        if job["report"]:
            job["proofs"] = store.report(key, number)["aperturas"]
            previews = list(_previews(case, job, capture))
            job["previews"] = [p for p in previews if p == "web" or p.startswith("M")]
            job["inspection"] = inspection(case, job["report"], capture, previews)
    job["shared"] = next((r["id"] for r in store.shares(True) if r["case_id"] == key), None)
    return job
