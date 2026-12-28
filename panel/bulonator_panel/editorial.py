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
    cabecera_del_informe,
    fuentes_del_informe,
    leer_evidencias,
    publicaciones,
)
from bulonator.nucleo.validacion import cita_en_texto

from .answers import links_in, variants
from .config import Pause
from .inspection import check_comparisons, missing_images
from .inspection import problems as media_problems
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
    names.extend(f"contraste-M{i}.json" for i in range(1, 7))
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


def approved_decision(case: Path, result: dict) -> dict:
    """Comprueba el mismo informe para la lectura, los envíos y las coincidencias."""
    facts = result["auditoria"].get("alcance") == "informe"
    data = read_json(case / ("veredicto.json" if facts else "resultado.json"))
    current = read_json(case.parent / f"auditoria-{result['auditoria']['rondas']}" / "dictamen.json")
    if (
        current["dictamen"] != "PALANTE"
        or current.get("alcance", "completo") != ("informe" if facts else "completo")
        or current["borrador"] != fingerprint(case)
        or data != {k: v for k, v in result.items() if k not in ("aperturas", "compartible")}
    ):
        raise ValueError("El informe o su aprobación han cambiado.")
    return current


def exact_url(url: str):
    return urldefrag(check_url(url)).url


def targets(case: Path, *, facts=False) -> dict[str, list]:
    """Hasta los enlaces secundarios de los textos se comprueban. Una captura privada no se publica."""
    refs: dict[str, list] = {}
    for src in fuentes_del_informe(read(case, "informe.md")):
        if src.url:
            refs.setdefault(exact_url(src.url), [])
    if not facts:
        for url in links_in(read(case, "publicacion.md")):
            try:
                refs.setdefault(exact_url(url), [])
            except ValueError:
                # Es un error de publicación. Nunca se visita una URL insegura.
                continue
    for ev in leer_evidencias(case):
        if ev.url and not ev.id.startswith("E-C-") and ev.tipo != "herramienta":
            refs.setdefault(exact_url(ev.url), []).append(ev)
    return refs


def private_result(candidate: dict) -> dict:
    """Proyección estricta. Nunca graba un resultado completo a partir de una aprobación parcial."""
    candidate["publicaciones"] = {}
    candidate["archivos"].pop("publicacion", None)
    candidate["auditoria"]["alcance"] = "informe"
    return candidate


def check_draft(case: Path) -> dict:
    validation = nucleo.validar(case)
    problems, messages = [], []
    docs = documents(case)
    for name in BASE:
        if name not in docs or not read(case, name).strip():
            (messages if name == "publicacion.md" else problems).append(f"Falta {name}.")
    if not any(n.startswith("evidencias/verificador-") for n in docs):
        problems.append("Falta el documento del verificador.")
    info = cabecera_del_informe(read(case, "informe.md"))
    publication = read(case, "publicacion.md")
    reply = publicaciones(publication).get("mensajeria", "").strip()
    if not reply:
        messages.append("Falta el bloque de respuesta para WhatsApp.")
    answers = {}
    if not info.get("confianza") or not info.get("calificacion") or not info.get("titular"):
        problems.append("Revisa el titular, la calificación y la confianza del informe.")
    else:
        candidate = nucleo.construir_resultado(
            case, info["calificacion"], info["confianza"], "PALANTE", 1, subtipo=info["subtipo"]
        )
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
            if not linked:
                problems.append("Falta una fuente pública del informe con evidencia y cita literal.")
            try:
                for url in links_in(publication):
                    exact_url(url)
                in_reply = {exact_url(u) for u in links_in(reply)}
                if not in_reply or not in_reply <= linked:
                    messages.append("Usa en WhatsApp solo URL literales de Fuentes con evidencia y cita.")
                else:
                    answers = variants(candidate, publication)
            except ValueError as exc:
                messages.append(str(exc))
        problems.extend(media_problems(case, candidate))
        # La calificación, los límites y la estructura se verifican incluso sin publicación.
        problems.extend(nucleo.comprobar_resultado(private_result(candidate), solo_informe=True))
    if any(
        w["codigo"] in {"falso_con_pocas_fuentes", "cita_de_texto_manual", "cita_larga"}
        for w in validation["avisos"]
    ):
        problems.append(
            "Resuelve los avisos sobre la independencia de las fuentes, textos manuales o citas largas."
        )
    facts_ok = not problems and all(e["archivo"] == "publicacion.md" for e in validation["errores"])
    return {
        "ok": bool(validation["ok"] and facts_ok and not messages),
        "informe_ok": facts_ok,
        "errores": validation["errores"],
        "avisos": [w for w in validation["avisos"] if w["codigo"] != "sin_resultado"],
        "resumen": validation["resumen"],
        "pendiente": problems + messages,
        "pendiente_informe": problems,
        "reabrir": list(targets(case)),
        "reabrir_informe": list(targets(case, facts=True)),
        "respuestas": answers,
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
        self.seen: set[str] = set()

    def missing_images(self):
        return missing_images(self.case, self.seen)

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

    def pending(self, *, facts=False):
        proof = self.proofs()
        return [
            url
            for url in targets(self.case, facts=facts)
            if url not in proof or not all(proof[url]["coincidencias"].values())
        ]

    def record(self, decision: str, reasoning: str, *, scope="completo"):
        if self.decision.exists():
            raise ValueError("Esta ronda ya se ha cerrado.")
        if decision not in nucleo.reglas()["auditoria"]["dictamenes"] or not 80 <= len(reasoning) <= 40000:
            raise ValueError("Es necesario un dictamen y una justificación de 80 a 40 000 caracteres.")
        if self.signature != fingerprint(self.case):
            raise ValueError("El borrador ha cambiado.")
        facts = scope == "informe"
        if scope not in ("completo", "informe") or (facts and decision != "PALANTE"):
            raise ValueError("Solo se puede delimitar una aprobación explícita.")
        if decision == "PALANTE" and self.missing_images():
            raise ValueError(
                "Usa ver_imagen para comprobar estas imágenes: " + ", ".join(self.missing_images())
            )
        if decision == "PALANTE" and (
            self.pending(facts=facts) or not check_draft(self.case)["informe_ok" if facts else "ok"]
        ):
            raise ValueError("Quedan errores o fuentes sin verificar. Revisa validar y las citas.")
        wanted = targets(self.case, facts=facts)
        data = {
            "ronda": self.number,
            "dictamen": decision,
            "alcance": scope,
            "imagenes": sorted(self.seen),
            "motivo": reasoning,
            "borrador": self.signature,
            "fecha": stamp(),
            "id": secrets.token_hex(16),
            "aperturas": [p["id"] for u, p in self.proofs().items() if u in wanted],
        }
        write_json(self.decision, data)
        return data

    def verify(self, receipts: set[str], *, seen=None):
        if not self.decision.exists():
            raise Pause("revision", "La auditoría no entregó un dictamen comprobable.")
        data = read_json(self.decision)
        proofs = self.proofs()
        approval = data["dictamen"] == "PALANTE"
        scope = data.get("alcance", "completo")
        if (
            scope not in ("completo", "informe")
            or (scope == "informe" and not approval)
            or data["id"] not in receipts
            or data["borrador"] != fingerprint(self.case)
            or data["ronda"] != self.number
            or data["dictamen"] not in nucleo.reglas()["auditoria"]["dictamenes"]
            or (
                approval
                and (
                    self.pending(facts=scope == "informe")
                    or missing_images(self.case, set(data.get("imagenes", [])))
                    or (seen is not None and not set(data.get("imagenes", [])) <= seen)
                    or set(data["aperturas"]) != {p["id"] for p in proofs.values()}
                    or not set(data["aperturas"]) <= receipts
                )
            )
        ):
            raise Pause("revision", "La auditoría no acredita las fuentes de esta versión del informe.")
        return data


def complete(case: Path, auditor: Audit, receipts: set[str], models: dict, *, delivered=False, seen=None):
    """Generar el resultado tras finalizar el proceso y volver a comprobarlo desde disco."""
    decision = auditor.verify(receipts, seen=seen)
    check_comparisons(case)
    facts = decision.get("alcance") == "informe"
    if decision["dictamen"] != "PALANTE" or not check_draft(case)["informe_ok" if facts else "ok"]:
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
    path = case / ("veredicto.json" if facts else "resultado.json")
    if (case / ("resultado.json" if facts else "veredicto.json")).exists():
        raise Pause("revision", "Conflicto en el alcance de la revisión.")
    expected = nucleo.construir_resultado(case, **params)
    # El Mac y el servidor pueden tener días locales distintos al cerrar una comprobación.
    expected["fecha"] = datetime.fromisoformat(decision["fecha"]).date().isoformat()
    if facts:
        private_result(expected)
    if not delivered:
        write_json(path, expected)
    try:
        result = read_json(path)
    except (OSError, json.JSONDecodeError):
        raise Pause("revision", "No se pudo leer el resultado final.") from None
    if (
        result != expected
        or nucleo.comprobar_resultado(result, solo_informe=facts)
        or not nucleo.validar(case, solo_informe=facts)["ok"]
        or auditor.signature != fingerprint(case)
    ):
        raise Pause("revision", "El resultado no coincide con los documentos auditados.")
    result["aperturas"] = list(auditor.proofs().values())
    result["compartible"] = not facts and result["calificacion"] not in ("SIN VEREDICTO", "NO VERIFICABLE")
    return result
