"""Une el análisis de cada imagen con su propia evidencia. No infiere un fraude del EXIF."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from bulonator.nucleo.documentos import leer_evidencias, secciones, sin_comentarios

from .payload import read_json

CATEGORIES = {
    "auténtico-en-su-contexto": "context",
    "descontextualizado": "misleading",
    "descontextualizado (fecha)": "date",
    "manipulado": "edited",
    "manipulado (recorte)": "clip",
    "generado-con-ia": "ai",
    "no-determinado (indicios de ia)": "possible_ai",
    "no-determinado": "unknown",
}


def category(value: str) -> str:
    return CATEGORIES.get(" ".join(value.replace("`", "").replace("**", "").lower().split()), "")


def contrasts(case: Path) -> list:
    return [read_json(p) for p in sorted(case.glob("contraste-M[1-6].json"))]


def missing_images(case: Path, seen: set[str]) -> list:
    missing = []
    for item in read_json(case / "captura.json").get("media", []):
        if not item.get("verificar_imagen"):
            continue
        images = item.get("imagenes", [])
        overview = next((name for name in images if name.endswith(("/imagen.jpg", "/resumen.jpg"))), None)
        if not overview:
            missing.append(f"Falta vista de {item['id']}")
        elif overview not in seen:
            missing.append(overview)
    for comparison in contrasts(case):
        for view in comparison["vistas"].values():
            if view["archivo"] not in seen:
                missing.append(view["archivo"])
    return missing


def check_comparisons(case: Path):
    for entry in contrasts(case):
        index = entry["id"][1:]
        if set(entry["vistas"]) != {"A" + index, "B" + index}:
            raise ValueError("Comparación incompleta.")
        for code, view in entry["vistas"].items():
            name = f"media/vista-{code}.jpg"
            if view["archivo"] != name or not re.fullmatch(r"[AB][1-6]", code):
                raise ValueError("Vista no reconocida.")
            file = case / name
            if (
                not file.is_file()
                or file.stat().st_size > 2 * 1024 * 1024
                or hashlib.sha256(file.read_bytes()).hexdigest() != view["sha256"]
            ):
                raise ValueError("La comparación ha cambiado.")


def explanation(markdown: str, label: str) -> str:
    for title, body in secciones(markdown, 3):
        if re.match(rf"^{re.escape(label)}\s*[:.]", title):
            return sin_comentarios(body).strip().split("\n\n")[0].strip()
    return ""


def problems(case: Path, candidate: dict) -> list[str]:
    """La conclusión visual se exige para adjuntos y vídeos, no para las miniaturas de un artículo."""
    media = read_json(case / "captura.json").get("media", [])
    required = {m["id"] for m in media if m.get("verificar_imagen")}
    required.update(c["id"] for c in contrasts(case))
    if not required:
        return []
    evidence = {ev.id: ev for ev in leer_evidencias(case)}
    public = {source["url"] for source in candidate["fuentes"]}
    markdown = (case / "informe.md").read_text(encoding="utf-8")
    errors = []
    for label in sorted(required):
        rows = [row for row in candidate["multimedia"] if row["id"] == label]
        if len(rows) != 1 or not (case / "evidencias" / f"multimedia-{label}.md").is_file():
            errors.append(f"Falta el apartado único ### {label}: descripción → estado y su ficha multimedia.")
            continue
        row = rows[0]
        code = category(row["veredicto"])
        if not code or len(explanation(markdown, label)) < 12:
            errors.append(f"{label} necesita explicación y estado literal entre {', '.join(CATEGORIES)}.")
            continue
        refs = [evidence[k] for k in row["evidencias"] if k in evidence and not k.startswith("E-C-")]
        linked = [
            ev
            for ev in refs
            if ev.url and ev.url in public and ev.citas and ev.tipo not in ("archivo", "herramienta")
        ]
        if code not in ("unknown", "possible_ai") and not linked:
            errors.append(
                f"{label} necesita evidencia pública citada en ese apartado. Si falta, usa no-determinado."
            )
        if code == "ai" and not any(
            ev.tipo in ("primaria-oficial", "primaria-documental", "experta", "verificador") for ev in linked
        ):
            errors.append(f"{label} necesita prueba de origen para afirmar que es IA. Los indicios no bastan.")
        if code == "possible_ai" and not refs:
            errors.append(f"Documenta los indicios de IA de {label} y sus límites o usa no-determinado.")
    return errors


def inspection(case: Path, report: dict, capture: dict, previews: list) -> list:
    """Solo para el titular y sobre un informe aprobado. Las muestras caducan por separado."""
    items = {m["id"]: m for m in capture.get("media", []) if m.get("tipo") in ("Imagen", "Vídeo")}
    compared = {c["id"]: c for c in contrasts(case)}
    markdown = (case / "informe.md").read_text(encoding="utf-8")
    results = []
    for row in report.get("multimedia", []):
        mid = row["id"]
        if mid not in items:
            continue
        original = items[mid]
        data = {
            "id": mid,
            "kind": original["tipo"],
            "finding": category(row["veredicto"]) or "other",
            "label": row["veredicto"],
            "description": row["descripcion"],
            "explanation": explanation(markdown, mid),
            "proofs": row.get("pruebas", []),
            "markers": bool(original.get("indicios_ia_en_metadatos")),
            "manifest": bool(original.get("c2pa")),
            "scenes": original.get("cambios_de_plano_s", []),
        }
        pair = compared.get(mid)
        if pair and all(code in previews for code in pair["vistas"]):
            data["pair"] = [{"code": k, "time": v["segundo"]} for k, v in sorted(pair["vistas"].items())]
            data["identical"] = pair["misma_huella"]
            data["frames"] = pair["pares_en_orden"]
            data["duration"] = [pair["duracion_recibida"], pair["duracion_publica"]]
        results.append(data)
    return results
