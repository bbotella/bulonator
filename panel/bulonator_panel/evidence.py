"""Pruebas trazables a la ronda aprobada, sin exponer los documentos internos."""

from __future__ import annotations

import hashlib
import re
from itertools import zip_longest
from pathlib import Path
from urllib.parse import urlsplit

from bulonator.nucleo.documentos import leer_evidencias
from bulonator.nucleo.validacion import fragmentos

from .editorial import exact_url
from .payload import read_json


def _excerpt(quotes: list[str], text: str) -> str:
    """Devuelve texto de la fuente, nunca una traducción o una elipsis del redactor."""
    text = " ".join(text.split())
    for quote in sorted(quotes, key=lambda q: len(q.split()) >= 8, reverse=True):
        for part in fragmentos(quote):
            words = re.findall(r"\w+", part)
            if len(words) < 3:
                continue
            # Solo se toleran cambios de puntuación y espaciado entre palabras.
            pattern = r"\W+".join(re.escape(word) for word in words[:25])
            match = re.search(r"\b" + pattern + r"\b", text, re.IGNORECASE)
            if not match:
                continue
            excerpt = match[0]
            # Si empieza a media frase, conservar también el sujeto cuando cabe en la cita breve.
            if excerpt[0].islower() and match.start():
                prefix = re.split(r"[.:!?]\s+", text[max(0, match.start() - 150) : match.start()])[-1]
                if prefix[:1].isupper() and len(prefix.split()) + len(words) <= 25:
                    excerpt = prefix + excerpt
            if len(excerpt) <= 320:
                return excerpt + (" […]" if len(words) > 25 else "")
    return ""


def _locator(url: str, where: str) -> str:
    """Respeta el fragmento original. Solo enlaza páginas y tiempos explícitos."""
    parts = urlsplit(url)
    if not parts.fragment:
        page = re.search(r"\bp(?:ág(?:ina)?|ag(?:ina)?)?\.?\s+([1-9]\d{0,4})\b", where, re.IGNORECASE)
        if page and parts.path.lower().endswith(".pdf"):
            return f"{url}#page={page[1]}"
        time = re.search(r"\b(?:min(?:uto)?\.?|tiempo)\s+(\d{1,3}):([0-5]\d)\b(?!:)", where, re.IGNORECASE)
        if time and parts.path.lower().endswith((".mp4", ".webm", ".mp3", ".ogg")):
            return f"{url}#t={int(time[1]) * 60 + int(time[2])}"
    return url


def audited_evidence(case: Path, result: dict, decision: dict) -> dict:
    """Une por ID de evidencia y URL, y comprueba los recibos y sus bytes antes de citar."""
    folder = case.parent / f"auditoria-{decision['ronda']}"
    proofs = {p["id"]: p for p in result["aperturas"]}
    if set(decision["aperturas"]) != proofs.keys() or decision["ronda"] != result["auditoria"]["rondas"]:
        raise ValueError("Ronda incoherente.")
    by_url = {}
    for entry in leer_evidencias(case):
        if entry.url and entry.tipo not in ("archivo", "herramienta") and not entry.id.startswith("E-C-"):
            by_url.setdefault(exact_url(entry.url), []).append(entry)
    out = {}
    for receipt, proof in proofs.items():
        if not re.fullmatch(r"[a-f0-9]{32}", receipt) or proof["borrador"] != decision["borrador"]:
            raise ValueError("Recibo no válido.")
        raw = (folder / f"{receipt}.txt").read_bytes()
        if hashlib.sha256(raw).hexdigest() != proof["sha256"] or read_json(folder / f"{receipt}.json") != proof:
            raise ValueError("La fuente reabierta ha cambiado.")
        entries = by_url.get(proof["url"], [])
        if not entries:
            continue
        text = raw.decode("utf-8")
        for entry in entries:
            if proof["coincidencias"].get(entry.id) is not True:
                raise ValueError("La cita no se ha verificado.")
            quote = _excerpt(entry.citas, text)
            if not quote:
                continue
            where = entry.campo("Ubicación")
            out[entry.id] = {
                "url": entry.url,
                "enlace": _locator(entry.url, where),
                "cita": quote,
                "ubicacion": where,
                "demuestra": entry.campo("Qué demuestra"),
                "limite": entry.campo("Qué NO demuestra"),
                "fecha": proof["fecha"],
            }
    return out


def rank_proofs(report: dict, evidence: dict) -> None:
    """Orden de lectura del titular. Conserva todos los ID originales del informe auditado."""
    sources = {exact_url(s["url"]): s for s in reversed(report["fuentes"])}
    for entry in evidence.values():
        source = sources.get(exact_url(entry["url"]), {})
        entry["n"] = source.get("n")
        entry["primaria"] = source.get("tipo") in ("primaria-oficial", "primaria-documental")
    for item in [*report["afirmaciones"], *report["multimedia"]]:
        own = f"E-{item['id']}-"
        refs = [ref for ref in dict.fromkeys(item.get("evidencias", [])) if ref in evidence]
        refs.sort(
            key=lambda ref: (
                not evidence[ref]["primaria"],
                not ref.startswith(own),
                evidence[ref]["n"] or 10_000,
            )
        )
        # Una misma frase puede aparecer en dos fichas, a veces con una cita más corta.
        by_source = {}
        selected = []
        for ref in refs:
            ev = evidence[ref]
            quotes = by_source.setdefault(exact_url(ev["url"]), [])
            if not any(ev["cita"] in other for other in quotes):
                selected.append(ref)
                quotes.append(ev["cita"])
        item["pruebas"] = selected


def previous_report(report: dict, evidence: dict) -> dict:
    """Antecedentes acotados, sin conversación, notas, adjuntos ni IDs privados."""
    previous = {k: report[k] for k in ("fecha", "calificacion", "titular", "resumen")}
    previous["afirmaciones"] = [c["texto"][:600] for c in report["afirmaciones"][:8]]
    previous["limites"] = [s[:400] for s in report["limitaciones"][:4]]
    sources = {}
    public = {exact_url(s["url"]) for s in report["fuentes"]}
    # Dar cabida a las distintas afirmaciones antes de añadir la segunda fuente de una misma frase.
    rows = (c["pruebas"] for c in [*report["afirmaciones"], *report["multimedia"]])
    for column in zip_longest(*rows):
        for ref in column:
            ev = evidence.get(ref)
            if ev and len(sources) < 6 and len(ev["url"]) <= 2048 and exact_url(ev["url"]) in public:
                sources.setdefault(
                    exact_url(ev["url"]),
                    {"url": ev["url"], "cita": ev["cita"], "ubicacion": ev["ubicacion"][:300]},
                )
    previous["fuentes"] = list(sources.values())
    return previous
