"""Vistas mínimas para el cliente. No se sirve el árbol de trabajo del modelo."""

from __future__ import annotations

from pathlib import Path

from bulonator.nucleo.documentos import sin_comentarios
from markdown_it import MarkdownIt

from .editorial import fingerprint, read
from .network import check_url
from .payload import read_json
from .store import Conflict, Store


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
    if public["compartible"]:
        public["respuesta"] = result["publicaciones"]["mensajeria"]
    public["rondas"] = result["auditoria"]["rondas"]
    return public


def verified(store: Store, job: dict, number: int):
    result = store.report(job["id"], number)
    if not result:
        return None
    attempt = store.attempt_dir({**job, "attempt": number})
    case = attempt / "trabajo"
    try:
        data = read_json(case / "resultado.json")
        current = read_json(attempt / f"auditoria-{result['auditoria']['rondas']}" / "dictamen.json")
        if (
            current["dictamen"] != "PALANTE"
            or current["borrador"] != fingerprint(case)
            or data != {k: v for k, v in result.items() if k not in ("aperturas", "compartible")}
        ):
            raise ValueError()
        return publication(result, case)
    except (OSError, KeyError, TypeError, ValueError):
        raise Conflict("Los documentos han cambiado o faltan. La entrega está bloqueada.") from None


def detail(store: Store, key: str, number: int | None):
    job = store.get(key, history=True)
    number = number if number is not None else job["attempt"]
    if number != job["attempt"] and not any(h["number"] == number for h in job["history"]):
        raise KeyError(key)
    job["viewing"] = number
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
        if (case / "03-auditoria.md").is_file():
            job["audit"] = render(read(case, "03-auditoria.md"))
        job["report"] = verified(store, job, number)
        if job["report"]:
            job["proofs"] = store.report(key, number)["aperturas"]
    job["shared"] = next((r["id"] for r in store.shares(True) if r["case_id"] == key), None)
    return job
