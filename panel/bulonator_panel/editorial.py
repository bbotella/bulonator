"""Pruebas que conserva el trabajador, fuera de los documentos editables por el modelo."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime
from pathlib import Path
from urllib.parse import urldefrag

from bulonator import nucleo
from bulonator.nucleo.documentos import (
    URL_RE,
    cabecera_del_informe,
    fuentes_del_informe,
    leer_evidencias,
    publicaciones,
)
from bulonator.nucleo.validacion import cita_en_texto

from .config import Pause
from .network import check_url
from .payload import read_json, write_json

EDITABLE = re.compile(
    r"(?:01-captura|02-afirmaciones|informe|publicacion|"
    r"evidencias/(?:verificador-A[1-9]\d?|multimedia-M[1-9]\d?|origen|captura))\.md"
)
BASE = ("01-captura.md", "02-afirmaciones.md", "informe.md", "publicacion.md", "evidencias/origen.md")
MAX_ROUNDS = nucleo.reglas()["auditoria"]["rondas_max"]


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def documents(case: Path) -> dict[str, Path]:
    names = [*BASE, "captura.json", "03-auditoria.md"]
    names.extend(
        "evidencias/" + p.name
        for p in (case / "evidencias").glob("*.md")
        if EDITABLE.fullmatch("evidencias/" + p.name)
    )
    return {name: case / name for name in sorted(set(names)) if (case / name).is_file()}


def fingerprint(case: Path) -> str:
    h = hashlib.sha256()
    for name, file in documents(case).items():
        if name != "03-auditoria.md":
            h.update(name.encode() + b"\0" + hashlib.sha256(file.read_bytes()).digest())
    return h.hexdigest()


def read(case: Path, name: str):
    return (case / name).read_text(encoding="utf-8") if (case / name).is_file() else ""


def exact_url(url: str):
    return urldefrag(check_url(url)).url


def targets(case: Path) -> dict[str, list]:
    """Hasta los enlaces secundarios de los textos se comprueban. Una captura privada no se publica."""
    refs: dict[str, list] = {}
    for src in fuentes_del_informe(read(case, "informe.md")):
        if src.url:
            refs.setdefault(exact_url(src.url), [])
    for url in URL_RE.findall(read(case, "publicacion.md")):
        refs.setdefault(exact_url(url.rstrip(".,;:»”")), [])
    for ev in leer_evidencias(case):
        if ev.url and not ev.id.startswith("E-C-") and ev.tipo != "herramienta":
            refs.setdefault(exact_url(ev.url), []).append(ev)
    return refs


def check_draft(case: Path) -> dict:
    validation = nucleo.validar(case)
    problems = []
    docs = documents(case)
    for name in BASE:
        if name not in docs or not read(case, name).strip():
            problems.append(f"Falta {name}.")
    if not any(n.startswith("evidencias/verificador-") for n in docs):
        problems.append("Falta el documento del verificador.")
    info = cabecera_del_informe(read(case, "informe.md"))
    reply = publicaciones(read(case, "publicacion.md")).get("mensajeria", "").strip()
    if not reply:
        problems.append("Falta el bloque de respuesta para WhatsApp.")
    if not info.get("confianza") or not info.get("calificacion") or not info.get("titular"):
        problems.append("Revisa el titular, la calificación y la confianza del informe.")
    else:
        candidate = nucleo.construir_resultado(
            case, info["calificacion"], info["confianza"], "PALANTE", 1, subtipo=info["subtipo"]
        )
        problems.extend(nucleo.comprobar_resultado(candidate))
        if not candidate["resumen"] or not candidate["afirmacion_central"]:
            problems.append("Falta el resumen o la afirmación central.")
        if info["calificacion"] not in ("SIN VEREDICTO", "NO VERIFICABLE"):
            if not candidate["afirmaciones"]:
                problems.append("Falta el desglose de afirmaciones en el informe.")
            supporting = {
                exact_url(e.url)
                for e in leer_evidencias(case)
                if e.url
                and e.citas
                and e.tipo not in ("archivo", "herramienta")
                and not e.id.startswith("E-C-")
            }
            linked = {exact_url(s["url"]) for s in candidate["fuentes"] if s["url"]} & supporting
            in_reply = {exact_url(u.rstrip(".,;:»”")) for u in URL_RE.findall(reply)}
            if not linked or not in_reply or not in_reply <= linked:
                problems.append(
                    "Incluye en la respuesta una URL pública literal de Fuentes con evidencia y cita. "
                    "Usa solo esas URL en la respuesta."
                )
    if any(
        w["codigo"] in {"falso_con_pocas_fuentes", "cita_de_texto_manual", "cita_larga"}
        for w in validation["avisos"]
    ):
        problems.append(
            "Resuelve los avisos sobre la independencia de las fuentes, textos manuales o citas largas."
        )
    return {
        "ok": bool(validation["ok"] and not problems),
        "errores": validation["errores"],
        "avisos": [w for w in validation["avisos"] if w["codigo"] != "sin_resultado"],
        "resumen": validation["resumen"],
        "pendiente": problems,
        "reabrir": list(targets(case)),
    }


def matches(evs: list, text: str) -> dict:
    return {
        ev.id: bool(ev.citas) and all(cita_en_texto(q, text) in ("exacta", "puntuacion") for q in ev.citas)
        for ev in evs
    }


class Audit:
    """Solo se construye en el proceso MCP del auditor y en el trabajador, una carpeta por ronda."""

    def __init__(self, case: Path, number: int):
        if not 1 <= number <= MAX_ROUNDS:
            raise ValueError("Ronda no válida.")
        self.case = case
        self.number = number
        self.root = case.parent / f"auditoria-{number}"
        self.root.mkdir(mode=0o700, exist_ok=True)
        self.decision = self.root / "dictamen.json"
        self.signature = fingerprint(case)

    def opened(self, url: str, data: dict):
        """Se llama únicamente tras una lectura de red. El texto nunca es un argumento del agente."""
        url = exact_url(url)
        content = data["texto"].strip()
        if not content:
            raise ValueError("La fuente está vacía.")
        receipt = secrets.token_hex(16)
        proof = {
            "id": receipt,
            "url": url,
            "final": check_url(data.get("url_final") or url),
            "fecha": stamp(),
            "borrador": self.signature,
            "coincidencias": matches(targets(self.case).get(url, []), content),
            "sha256": hashlib.sha256(content.encode()).hexdigest(),
        }
        (self.root / (receipt + ".txt")).write_text(content, encoding="utf-8")
        write_json(self.root / (receipt + ".json"), proof)
        return proof

    def proofs(self) -> dict:
        out = {}
        wanted = targets(self.case)
        # Una vez cerrada la ronda se usan los recibos elegidos, incluso tras trasladar los archivos.
        selected = set(read_json(self.decision)["aperturas"]) if self.decision.exists() else None
        for file in sorted(self.root.glob("?" * 32 + ".json"), key=lambda p: p.stat().st_mtime_ns):
            if selected is not None and file.stem not in selected:
                continue
            row = read_json(file)
            if row["borrador"] != self.signature or file.stem != row["id"] or row["url"] not in wanted:
                continue
            text = file.with_suffix(".txt").read_text(encoding="utf-8")
            if hashlib.sha256(text.encode()).hexdigest() != row["sha256"]:
                continue
            row["coincidencias"] = matches(wanted[row["url"]], text)
            out[row["url"]] = row
        return out

    def pending(self):
        proof = self.proofs()
        return [
            url
            for url in targets(self.case)
            if url not in proof or not all(proof[url]["coincidencias"].values())
        ]

    def record(self, decision: str, reasoning: str):
        if self.decision.exists():
            raise ValueError("Esta ronda ya se ha cerrado.")
        if decision not in nucleo.reglas()["auditoria"]["dictamenes"] or not 80 <= len(reasoning) <= 40000:
            raise ValueError("Es necesario un dictamen y una justificación de 80 a 40 000 caracteres.")
        if self.signature != fingerprint(self.case):
            raise ValueError("El borrador ha cambiado.")
        if decision == "PALANTE" and (self.pending() or not check_draft(self.case)["ok"]):
            raise ValueError("Quedan errores o fuentes sin verificar. Revisa validar y las citas.")
        data = {
            "ronda": self.number,
            "dictamen": decision,
            "motivo": reasoning,
            "borrador": self.signature,
            "fecha": stamp(),
            "id": secrets.token_hex(16),
            "aperturas": [p["id"] for p in self.proofs().values()],
        }
        write_json(self.decision, data)
        return data

    def verify(self, receipts: set[str]):
        if not self.decision.exists():
            raise Pause("revision", "La auditoría no entregó un dictamen comprobable.")
        data = read_json(self.decision)
        proofs = self.proofs()
        approval = data["dictamen"] == "PALANTE"
        if (
            data["id"] not in receipts
            or data["borrador"] != fingerprint(self.case)
            or data["ronda"] != self.number
            or data["dictamen"] not in nucleo.reglas()["auditoria"]["dictamenes"]
            or (
                approval
                and (
                    self.pending()
                    or set(data["aperturas"]) != {p["id"] for p in proofs.values()}
                    or not set(data["aperturas"]) <= receipts
                )
            )
        ):
            raise Pause("revision", "La auditoría no acredita las fuentes de esta versión del informe.")
        return data


def complete(case: Path, auditor: Audit, receipts: set[str], models: dict, *, delivered=False):
    """Generar el resultado tras finalizar el proceso y volver a comprobarlo desde disco."""
    decision = auditor.verify(receipts)
    if decision["dictamen"] != "PALANTE" or not check_draft(case)["ok"]:
        raise Pause("revision", "El informe requiere cambios. La respuesta se mantiene bloqueada.")
    info = cabecera_del_informe(read(case, "informe.md"))
    params = {
        "calificacion": info["calificacion"],
        "confianza": info["confianza"],
        "subtipo": info["subtipo"],
        "dictamen": decision["dictamen"],
        "rondas": auditor.number,
        "modelos": models,
    }
    if not delivered:
        nucleo.escribir_resultado(case, **params)
    try:
        result = read_json(case / "resultado.json")
    except (OSError, json.JSONDecodeError):
        raise Pause("revision", "No se pudo leer el resultado final.") from None
    if (
        result != nucleo.construir_resultado(case, **params)
        or nucleo.comprobar_resultado(result)
        or not nucleo.validar(case)["ok"]
        or auditor.signature != fingerprint(case)
    ):
        raise Pause("revision", "El resultado no coincide con los documentos auditados.")
    result["aperturas"] = list(auditor.proofs().values())
    result["compartible"] = result["calificacion"] not in ("SIN VEREDICTO", "NO VERIFICABLE")
    return result
