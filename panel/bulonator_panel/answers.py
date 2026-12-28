"""Variantes para el grupo familiar. La revisión ve exactamente los textos que se copiarán."""

from __future__ import annotations

import re
from urllib.parse import urldefrag

from bulonator.nucleo.documentos import URL_RE, calificacion_en, secciones

LABEL = {
    "FALSO": "Es un bulo.",
    "CONTEXTO": "Falta contexto.",
    "VERDADERO": "Es verdad.",
    "ALERTA": "Hay motivos para dudar.",
}
LIMITS = {"familiar": 260, "directa": 220}


def links_in(text: str) -> list[str]:
    return [u.rstrip(".,;:»”") for u in URL_RE.findall(text)]


def variants(result: dict, publication: str) -> dict[str, str]:
    """En informes anteriores solo añadimos tono al titular íntegro y su enlace ya revisados."""
    grade = result["calificacion"]
    detailed = result["publicaciones"].get("mensajeria", "").strip()
    if grade not in LABEL or not detailed:
        return {}
    sources = {urldefrag(f["url"]).url for f in result["fuentes"] if f.get("url")}
    link = next((u for u in links_in(detailed) if urldefrag(u).url in sources), None)
    if not link:
        raise ValueError("Incluye en WhatsApp una URL literal de las fuentes.")
    custom = {}
    for header, body in secciones(publication):
        key = header.strip().casefold()
        if key not in LIMITS:
            continue
        value = " ".join(body.split())
        if key in custom or not 12 <= len(value) <= LIMITS[key]:
            raise ValueError(f"Usa un único texto {key} de 12 a {LIMITS[key]} caracteres.")
        if re.search(
            r"https?://|www\.|\[\d+\]|[<>\x60]|\{\{|[\u200b-\u200f\u202a-\u202e]", value, re.IGNORECASE
        ):
            raise ValueError(f"Escribe la versión {key} en texto llano, sin enlaces ni referencias.")
        if calificacion_en(value) not in (None, grade):
            raise ValueError(f"Revisa la calificación en la versión {key}.")
        custom[key] = value
    if custom and (len(custom) != 2 or custom["familiar"] == custom["directa"]):
        raise ValueError("Escribe dos versiones distintas bajo ## Familiar y ## Directa.")
    headline = result["titular"].replace("**", "").strip()
    if not custom:
        custom = {
            "familiar": "Te paso lo que he encontrado. " + headline,
            "directa": LABEL[grade] + " " + headline,
        }
    return {
        **{k: text + "\n\n" + link + "\nVerificado con ayuda de IA." for k, text in custom.items()},
        "detallada": detailed,
    }
