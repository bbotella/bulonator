"""Tarjeta para mensajería. El QR contiene una fuente comprobada, nunca el enlace al caso."""

from __future__ import annotations

import io
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import reportlab
from bulonator.nucleo.documentos import URL_RE
from PIL import Image, ImageDraw, ImageFont
from reportlab.graphics.barcode import qrencoder

from .editorial import exact_url
from .store import Conflict

FONTS = Path(reportlab.__file__).parent / "fonts"
INK, GREEN, MUTED = "#122e30", "#09695b", "#466562"
CONCLUSIONS = {
    "FALSO": "Es un bulo",
    "VERDADERO": "Es verdad",
    "CONTEXTO": "Necesita contexto",
    "ALERTA": "Hay motivos para dudar",
}
TONES = {
    "FALSO": ("#a82e23", "#ffe4da"),
    "VERDADERO": ("#046454", "#d4f4e3"),
    "CONTEXTO": ("#774913", "#ffedc3"),
    "ALERTA": ("#97351d", "#ffe4cd"),
}


def source_link(report: dict, evidence: dict) -> str:
    if not report["compartible"] or report["calificacion"] not in TONES:
        raise Conflict("No hay una conclusión verificable que reenviar.")
    sources = {exact_url(s["url"]) for s in report["fuentes"]}
    supported = {exact_url(e["url"]) for e in evidence.values()}
    for url in URL_RE.findall(report["respuesta"]):
        url = url.rstrip(".,;:»”")
        if exact_url(url) in sources & supported:
            return url
    raise Conflict("La respuesta no tiene una fuente pública que se pueda acreditar.")


def clean(text: str) -> str:
    # Se conservan las cifras y los signos matemáticos. Se omiten los iconos de mensajería.
    text = re.sub(r"[\U0001f000-\U0001ffff\u2600-\u27bf\ufe0f\u200d]", "", text)
    text = re.sub(r"(?<!\w)[*_]+|[*_]+(?!\w)", "", text).replace(chr(96), "")
    return " ".join(text.replace("→", " - ").split())


def card_text(report: dict) -> tuple[str, str]:
    paragraphs = []
    for line in report["respuesta"].splitlines():
        content = clean(URL_RE.sub("", line)).strip(" \t:·-")
        if not content or re.fullmatch(
            r"fuentes?(?: oficiales?)?|más información|ver|consulta", content, re.IGNORECASE
        ):
            continue
        if re.match(
            r"^(?:verificad[oa]|comprobad[oa]|elaborad[oa]|bulonator)\b", content, re.IGNORECASE
        ) and re.search(r"\bIA\b|inteligencia artificial", content, re.IGNORECASE):
            continue
        paragraphs.append(content)
    text = "\n".join(paragraphs)
    text = re.sub(r"^" + re.escape(report["calificacion"]) + r"\b[\s:.,·—–-]*", "", text, flags=re.IGNORECASE)
    title, _, context = text.partition("\n")
    if len(title) < 18 or len(title) > 200 or not context:
        title, context = clean(report["titular"]), clean(report["resumen"])
    if len(title) > 320 or len(context) > 1600:
        raise Conflict("Este caso necesita más espacio. Usa el informe PDF para conservar todos los matices.")
    return title[:1].upper() + title[1:], clean(context)


@lru_cache(maxsize=64)
def _font(size: int, bold=False):
    return ImageFont.truetype(str(FONTS / ("VeraBd.ttf" if bold else "Vera.ttf")), size)


def _lines(text: str, size: int, bold=False, width=936) -> list[str]:
    font = _font(size, bold)
    lines = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if font.getlength(trial) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        line = ""
        for char in word:
            if font.getlength(line + char) > width:
                lines.append(line)
                line = ""
            line += char
    if line:
        lines.append(line)
    return lines


def _qr(url: str) -> Image.Image | None:
    if not url.isascii() or len(url) > 400:
        return None
    qr = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    qr.addData(url)
    qr.make()
    size = qr.getModuleCount()
    scale = 258 // (size + 8)
    code = Image.new("RGB", (size + 8, size + 8), "white")
    for row in range(size):
        for col in range(size):
            if qr.isDark(row, col):
                code.putpixel((col + 4, row + 4), (5, 32, 35))
    return code.resize(((size + 8) * scale,) * 2, Image.Resampling.NEAREST)


def card(report: dict, source: str) -> bytes:
    title, explanation = card_text(report)
    verdict = report["calificacion"]
    accent, tint = TONES[verdict]
    site = urlsplit(source).hostname.removeprefix("www.")
    code = _qr(source)
    for size in range(68, 40, -2):
        body_size = min(43, round(0.7 * size))
        heading = _lines(title, size, True)
        body = _lines(explanation, body_size)
        line_h, line_b = int(size * 1.15), round(body_size * 1.36)
        height = len(heading) * line_h + len(body) * line_b + 76
        if height <= 604:
            break
    footer = max(994, height + 391)
    if footer > 1610:
        raise Conflict("El texto es demasiado largo para la tarjeta. Descarga el informe PDF.")
    image = Image.new("RGB", (1080, footer + 356), "#fafbf6")
    draw = ImageDraw.Draw(image)

    def label(x, y, text, size, bold=False, color=INK, anchor="lt"):
        draw.text((x, y), text, fill=color, font=_font(size, bold), anchor=anchor)

    # Marca, fecha y veredicto legible incluso en escala de grises.
    draw.rounded_rectangle((72, 60, 148, 136), radius=22, fill=GREEN)
    draw.ellipse((86, 74, 124, 112), outline="white", width=5)
    draw.line((119, 106, 134, 121), fill="white", width=5)
    draw.line([(97, 93), (104, 100), (115, 86)], fill="#aaf0cf", width=5)
    label(170, 80, "Bulonator", 45, True)
    label(1008, 88, "/".join(reversed(report["fecha"].split("-"))), 32, False, MUTED, "rt")
    draw.line((72, 174, 1008, 174), fill="#cbdbd3", width=3)
    conclusion = CONCLUSIONS[verdict]
    tag = round(_font(38, True).getlength(conclusion)) + 63
    draw.rounded_rectangle((72, 214, 72 + tag, 292), radius=22, fill=tint)
    label(103, 239, conclusion, 38, True, accent)
    label(1008, 241, "Confianza " + report["confianza"].lower(), 30, False, MUTED, "rt")
    label(72, 342, "LO QUE HEMOS COMPROBADO", 25, True, GREEN)
    y = 400
    for line in heading:
        label(72, y, line, size, True)
        y += line_h
    y += 42
    for line in body:
        label(72, y, line, body_size, False, "#34504d")
        y += line_b

    draw.rectangle((0, footer, 1080, image.height), fill="#103f3c")
    draw.rectangle((72, footer, 175, footer + 7), fill="#92e5b9")
    label(72, footer + 61, "FUENTE CONSULTADA", 25, True, "#9fe9c5")
    domain = _lines(site, 39, True, 616 if code else 936)
    if len(domain) > 2:
        raise Conflict("El dominio de la fuente es demasiado largo para la tarjeta.")
    for i, line in enumerate(domain):
        label(72, footer + 111 + i * 48, line, 39, True, "white")
    if code:
        label(
            72, footer + 170 + (len(domain) - 1) * 48, "Escanea el QR para abrir la fuente.", 28, False, "white"
        )
        image.paste(code, (1008 - code.width, footer + (356 - code.height) // 2))
    label(72, footer + 278, "Verificación con asistencia de IA", 26, False, "#bbdcd4")
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()
