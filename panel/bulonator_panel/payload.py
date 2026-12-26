"""Datos y archivos que se intercambian entre el panel y el trabajador."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import MAX_CONTEXT, MAX_FILE, MAX_FILES, MAX_TEXT
from .network import check_url


def write_json(path: Path, obj: Any):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def identify(head: bytes) -> tuple[str, str]:
    if head.startswith(b"%PDF-"):
        return "Documento", "pdf"
    if head.startswith(b"\xff\xd8\xff"):
        return "Imagen", "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "Imagen", "png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "Imagen", "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "Imagen", "webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "Audio", "wav"
    if head[4:8] == b"ftyp":
        if head[8:12] in (b"heic", b"heix", b"mif1", b"avif", b"msf1"):
            return "Imagen", "heic"
        if head[8:12] in (b"M4A ", b"M4B "):
            return "Audio", "m4a"
        return "Vídeo", "mp4"
    if head.startswith(b"OggS"):
        return "Audio", "ogg"
    if head.startswith(b"fLaC"):
        return "Audio", "flac"
    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 255 and head[1] & 224 == 224):
        return "Audio", "mp3"
    if head.startswith(b"\x1aE\xdf\xa3"):
        return "Vídeo", "webm"
    raise ValueError("Formato no admitido. Adjunta una imagen, una grabación, un vídeo o un PDF.")


def make_input(text: str, url: str, context: str, files: list) -> dict:
    text, url, context = text.strip(), url.strip(), context.strip()
    if not url and text.lower().startswith(("https://", "http://")) and not any(c.isspace() for c in text):
        text, url = "", text
    if not (text or url or files):
        raise ValueError("Pega un mensaje, un enlace o adjunta un archivo.")
    if url:
        check_url(url)
    if len(text) > MAX_TEXT or len(context) > MAX_CONTEXT or "\x00" in text + context:
        raise ValueError("Revisa el tamaño del texto y el contexto.")
    if len(files) > MAX_FILES or sum(f["size"] for f in files) > MAX_FILE:
        raise ValueError("El máximo por caso es de cuatro archivos y 80 MB en total.")
    kind = files[0]["kind"] if files else "Enlace" if url else "Texto"
    return {
        "text": text,
        "context": context,
        "url": url,
        "files": files,
        "kind": kind,
        "received": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
