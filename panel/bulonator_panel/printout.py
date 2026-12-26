"""Informe portátil con texto seleccionable y enlaces solo a fuentes públicas reabiertas."""

from __future__ import annotations

import io
from html import escape
from urllib.parse import urlsplit

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak,
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from .artwork import FONTS, GREEN, INK, MUTED, TONES, clean
from .editorial import exact_url

pdfmetrics.registerFont(TTFont("BuloRegular", str(FONTS / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("BuloBold", str(FONTS / "VeraBd.ttf")))


def paragraph(text, size=10, *, bold=False, color=INK, gap=7, link=None, inset=0):
    style = ParagraphStyle(
        "body",
        fontName="BuloBold" if bold else "BuloRegular",
        fontSize=size,
        leading=size * 1.42,
        textColor=colors.HexColor(color),
        leftIndent=inset,
        spaceAfter=gap,
        allowWidows=False,
        allowOrphans=False,
        splitLongWords=True,
    )
    safe = escape(text)
    if link:
        safe = f'<link href="{escape(link, quote=True)}" underline="1">{safe}</link>'
    return Paragraph(safe, style)


def rule():
    return HRFlowable(width="100%", color=colors.HexColor("#cfded8"), spaceBefore=5, spaceAfter=12)


def section(title, minimum=110):
    return [CondPageBreak(minimum), Spacer(1, 8), paragraph(title, 14, bold=True, color=GREEN, gap=9)]


def _proofs(report, evidence):
    numbers = {exact_url(s["url"]): s["n"] for s in reversed(report["fuentes"])}
    seen = set()
    for claim in [*report["afirmaciones"], *report["multimedia"]]:
        title = claim.get("texto") or claim.get("descripcion") or ""
        rating = claim.get("valoracion") or claim.get("veredicto") or claim.get("calificacion")
        yield CondPageBreak(145)
        yield paragraph(f"{claim['id']}  /  {clean(rating or 'Sin calificación')}", 9, color=GREEN, bold=True)
        yield paragraph(clean(title), 12, bold=True, gap=12)
        found = False
        for ref in claim.get("evidencias", []):
            ev = evidence.get(ref)
            if not ev:
                continue
            url = exact_url(ev["url"])
            identity = claim["id"], url, ev["cita"]
            if identity in seen or url not in numbers:
                continue
            seen.add(identity)
            found = True
            host = urlsplit(url).hostname.removeprefix("www.")
            # Se imprime una cita reabierta. No se exportan notas privadas del expediente.
            label = f"[{numbers[url]}]  {host}"
            block = [
                paragraph(label, 9.5, bold=True, color=GREEN, link=ev["enlace"], inset=12, gap=5),
                paragraph("«" + ev["cita"] + "»", 10.5, inset=12, gap=6),
            ]
            if ev["ubicacion"] and ev["ubicacion"] not in ("—", "-"):
                block.append(paragraph(clean(ev["ubicacion"]), 9, color=MUTED, inset=12))
            yield KeepTogether([*block, rule()])
        if not found:
            yield paragraph("No consta una cita pública reproducible para esta afirmación.", color=MUTED)


def pdf(report: dict, evidence: dict) -> bytes:
    """Recibe una proyección de publicación y las citas asociadas, sin el caso ni su entrada."""
    out = io.BytesIO()
    date = "/".join(reversed(report["fecha"].split("-")))
    verdict = report["calificacion"]
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        topMargin=77,
        bottomMargin=65,
        leftMargin=49,
        rightMargin=49,
        title="Informe de verificación",
        author="Bulonator",
        creator="Bulonator",
    )

    def frame(canvas, doc):
        width, height = A4
        canvas.saveState()
        canvas.setFillColor(colors.HexColor(GREEN))
        canvas.setFont("BuloBold", 16)
        canvas.drawString(55, height - 46, "Bulonator")
        canvas.setStrokeColor(colors.HexColor("#cfded8"))
        canvas.line(55, height - 61, width - 55, height - 61)
        canvas.line(55, 53, width - 55, 53)
        canvas.setFont("BuloRegular", 9)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawRightString(width - 55, height - 45, f"Informe de verificación   /   {date}")
        canvas.drawString(
            55, 33, "Verificación con asistencia de IA   ·   Consulta las fuentes antes de reenviar."
        )
        canvas.drawRightString(width - 55, 33, f"Pág. {doc.page}")
        canvas.restoreState()

    rounds = report["rondas"]
    story = [
        paragraph(f"Veredicto sobre el mensaje   /   {verdict}", 11, bold=True, color=TONES[verdict][0]),
        paragraph(clean(report["titular"]), 21, bold=True, gap=12),
        paragraph(
            f"Confianza {report['confianza'].lower()}   ·   "
            + ("Una ronda de auditoría" if rounds == 1 else f"{rounds} rondas de auditoría"),
            10,
            color=MUTED,
            gap=15,
        ),
        paragraph(clean(report["resumen"]), 11, gap=13),
    ]
    if report["limitaciones"]:
        story.extend(section("Alcance y limitaciones"))
        for item in report["limitaciones"]:
            story.append(paragraph("•  " + clean(item), 9.5, color=MUTED))
    story.extend(section("Afirmaciones y pruebas", 230))
    story.extend(_proofs(report, evidence))
    story.extend(section("Fuentes consultadas"))
    for source in report["fuentes"]:
        url = source["url"]
        title = clean(source["referencia"].partition(url)[0]).rstrip(" :.,·–—<([")
        name = title or urlsplit(url).hostname.removeprefix("www.")
        story.append(
            KeepTogether(
                [
                    paragraph(f"[{source['n']}]  {name}", bold=True, gap=4),
                    paragraph(url, 9, color=GREEN, link=url, gap=10),
                ]
            )
        )
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return out.getvalue()
