"""Servidor MCP privado por stdio. El proceso de auditoría recibe otras capacidades."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Literal

from bulonator import nucleo
from mcp.server.fastmcp import FastMCP, Image

from .editorial import EDITABLE, Audit, check_draft, documents, exact_url
from .network import guard_connections, read_source
from .payload import read_json, write_json

COMMON = ("indice", "consultar", "ver_imagen", "leer", "validar", "contar")
RESEARCH = ("guardar", "solicitar_contexto", "fuente_oficial", "comparar_original")
REVIEW = ("dictaminar",)


def tools_for(audit: bool):
    return ["mcp__bulonator__" + name for name in COMMON + (REVIEW if audit else RESEARCH)]


def library(case: Path, *, audit=False):
    method = nucleo.metodologia()
    entries = documents(case)
    if not audit and (case.parent / "pendientes.md").is_file():
        entries["pendientes.md"] = case.parent / "pendientes.md"
    for folder, label in ((method.referencias, "references"), (method.plantillas, "templates")):
        for path in folder.iterdir():
            if path.suffix in (".md", ".json") and path.name != "herramientas-claude.md":
                entries[label + "/" + path.name] = path
    return entries


def pictures(case: Path):
    images = {
        p.relative_to(case).as_posix(): p
        for p in (case / "media").glob("M*/*.jpg")
        if re.fullmatch(r"media/M\d+/(imagen|resumen|fotograma-\d+)\.jpg", p.relative_to(case).as_posix())
    }
    for path in (case / "media").glob("vista-[AB][1-6].jpg"):
        images[path.relative_to(case).as_posix()] = path
    return images


def save(case: Path, name: str, content: str):
    if not EDITABLE.fullmatch(name) or not 1 <= len(content.strip()) <= 75000 or "\x00" in content:
        raise ValueError("Nombre, tamaño o documento no válido.")
    path = case / name
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        out.write(content.strip() + "\n")
    Path(out.name).replace(path)


def official(case: Path, task: str, query: str, code: str):
    if len(query) > 250 or not re.fullmatch(r"[a-zA-Z0-9._-]{0,40}", code):
        raise ValueError("Consulta no válida.")
    if task == "boe":
        return nucleo.boe(query, caso=case)
    if task == "sumario" and re.fullmatch(r"\d{4}-?\d\d-?\d\d", code):
        return nucleo.boe_sumario(code, query or None, caso=case)
    if task == "operaciones":
        return nucleo.ine_operaciones(query)
    if task == "tablas" and code:
        return nucleo.ine_tablas(code, query or None)
    if task == "datos" and code.isdigit():
        return nucleo.ine_datos(code, texto=query or None, caso=case)
    raise ValueError("Revisa la operación y el código.")


def server(case: Path, browsers: Path, number=0):
    mcp = FastMCP("bulonator", log_level="ERROR")
    audit = Audit(case, number) if number else None
    opened = 0
    comparisons = 0

    @mcp.tool()
    def indice() -> str:
        """Lista los documentos, referencias, plantillas e imágenes del caso. Solo se admiten estos nombres."""
        return json.dumps(
            {
                "documentos": list(library(case, audit=bool(audit))),
                "imagenes": list(pictures(case)),
                "ronda": number,
                "papel": "auditor" if audit else "investigación",
            },
            ensure_ascii=False,
        )

    @mcp.tool()
    def consultar(nombre: str, desde: int = 0) -> str:
        """Lee un documento, p. ej. captura.json o references/flujo.md. Desde indica el primer carácter."""
        path = library(case, audit=bool(audit)).get(nombre)
        if path is None or desde < 0:
            return "Documento no disponible. Usa indice."
        text = path.read_text(encoding="utf-8")
        end = desde + 24000
        return text[desde:end] + (f"\n[Continúa desde {end}]" if end < len(text) else "")

    @mcp.tool()
    def ver_imagen(nombre: str) -> Image:
        """Devuelve la imagen o el fotograma indicado en captura.json o en indice."""
        path = pictures(case).get(nombre)
        if not path:
            raise ValueError("Imagen no disponible. Usa indice.")
        image = Image(data=path.read_bytes(), format="jpeg")
        if audit:
            audit.seen.add(nombre)
        return image

    @mcp.tool()
    async def leer(url: str, buscar: str = "", desde: int = 0, navegador: bool = False) -> str:
        """Abre una URL pública y registra el texto. Para JavaScript usa navegador. Buscar localiza un pasaje."""
        nonlocal opened
        if opened >= 90 or desde < 0 or len(buscar) > 256:
            return "Se ha alcanzado un límite de lectura. Revisa los parámetros."
        opened += 1
        if audit and audit.decision.exists():
            return "La ronda ya se ha cerrado."
        try:
            url = exact_url(url)
            data = await asyncio.to_thread(read_source, audit.root if audit else case, url, browsers, navegador)
            text = data["texto"]
            found = text.lower().find(buscar.lower(), desde) if buscar else -1
            start = max(0, found - 900) if found >= 0 else desde
            result = {k: data.get(k) for k in ("url", "url_final", "titulo", "fecha_publicacion")}
            result.update(caracteres=len(text), desde=start, texto=text[start : start + 12500])
            if buscar:
                result["hallado"] = found >= 0
            if audit:
                receipt = audit.opened(url, data)
                result["citas"] = receipt["coincidencias"]
                result["registro"] = "prueba_" + receipt["id"]
            return json.dumps(result, ensure_ascii=False)
        except Exception:  # noqa: BLE001 - los fallos de los proveedores no se exponen al modelo.
            return "No se pudo leer o registrar esta página. Prueba otra fuente pública, sin eludir bloqueos."

    @mcp.tool()
    def validar() -> str:
        """Comprueba citas, informe, textos, enlaces y estructura. Incluye las URL que debe reabrir el auditor."""
        try:
            data = check_draft(case)
            if audit:
                data["faltan_reaperturas_o_citas"] = audit.pending()
                data["faltan_para_informe"] = audit.pending(facts=True)
                data["imagenes_pendientes"] = audit.missing_images()
            return json.dumps(data, ensure_ascii=False)[:22000]
        except ValueError:
            return "Revisa las URL y los tipos de fuente del borrador."

    @mcp.tool()
    def contar(texto: str) -> str:
        """Mide una publicación con las reglas de las plataformas."""
        return json.dumps(nucleo.contar(texto[:8000]), ensure_ascii=False)

    if audit:

        @mcp.tool()
        def dictaminar(
            dictamen: Literal["PALANTE", "CAMBIOS", "VETO"],
            motivo: str,
            alcance: Literal["completo", "informe"] = "completo",
        ) -> str:
            """Cierra una vez. PALANTE con alcance informe excluye todos los textos para redes."""
            try:
                data = audit.record(dictamen, motivo, scope=alcance)
                return "Dictamen registrado. prueba_" + data["id"]
            except ValueError as exc:
                return "No se ha registrado. " + str(exc)
    else:

        @mcp.tool()
        async def comparar_original(elemento: str, url: str) -> str:
            """Coteja M1, M2… con una imagen o vídeo público localizado. No sube el adjunto. Usa ver_imagen."""
            nonlocal comparisons
            from .visual import compare

            if comparisons >= 5:
                return "Has agotado las comparaciones de esta fase."
            comparisons += 1
            try:
                result = await asyncio.to_thread(compare, case, elemento, url, browsers)
                return json.dumps(result, ensure_ascii=False)
            except Exception:  # noqa: BLE001 - captura opcional sin exponer errores del proveedor
                return "No se pudo comparar. Prueba el enlace público directo o documenta el límite."

        @mcp.tool()
        def guardar(nombre: str, contenido: str) -> str:
            """Sustituye el Markdown completo. Se limita a documentos editoriales y evidencias del caso."""
            save(case, nombre, contenido)
            return "Guardado " + nombre

        @mcp.tool()
        def solicitar_contexto(pregunta: str) -> str:
            """Solo ante material imprescindible ausente. Detiene el caso y pide una aclaración al propietario."""
            if not 6 <= len(pregunta.strip()) <= 450 or re.search(r"https?://|www\.", pregunta, re.IGNORECASE):
                return "Haz una pregunta breve sin enlaces."
            write_json(case.parent / "pregunta.json", {"pregunta": pregunta.strip()})
            return "Pregunta registrada. Termina la investigación."

        @mcp.tool()
        async def fuente_oficial(
            operacion: Literal["boe", "sumario", "operaciones", "tablas", "datos"],
            consulta: str = "",
            codigo: str = "",
        ) -> str:
            """Consulta BOE, sumario (fecha en codigo) o INE (operaciones, tablas, datos). Abre la URL con leer."""
            try:
                result = await asyncio.to_thread(official, case, operacion, consulta, codigo)
                return json.dumps(result, ensure_ascii=False)[:15000]
            except Exception:  # noqa: BLE001 - los fallos de los proveedores no se exponen al modelo.
                return "Consulta no disponible. Prueba la web pública del organismo."

    return mcp


def main():
    os.umask(0o077)
    guard_connections()
    case = Path(sys.argv[1]).resolve()
    if case.name != "trabajo" or not read_json(case / "captura.json"):
        raise ValueError("Falta la captura del caso.")
    server(case, Path(sys.argv[2]), int(sys.argv[3])).run(transport="stdio")


if __name__ == "__main__":
    main()
