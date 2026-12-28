"""Formato del canal privado de trabajo sobre SSH. Sin terminal, tar ni rutas arbitrarias."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .editorial import EDITABLE

VERSION = 2
BLOCK = 256 * 1024
MAX_LINE = 512 * 1024
MAX_PACKAGE = 300 * 1024 * 1024
EXTRA = re.compile(
    r"actividad\.jsonl|trabajo/(?:03-auditoria\.md|resultado\.json|veredicto\.json|captura\.json|"
    r"contraste-M[1-6]\.json|media/(?:vista-(?:web|[ABM][1-6])\.jpg|memoria\.json)|"
    r"evidencias/(?:busquedas\.jsonl|paginas/(?:indice\.jsonl|p-[a-f0-9]{12}-[a-z]+\.txt)|"
    r"docs/[A-Za-z0-9._-]{1,140}\.pdf))|auditoria-[12]/(?:dictamen\.json|[0-9a-f]{32}\.(?:json|txt))"
)


def encode(data: dict):
    line = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode() + b"\n"
    if len(line) > MAX_LINE:
        raise ValueError("Mensaje de control demasiado largo.")
    return line


def accept(name: str):
    return bool(EXTRA.fullmatch(name) or name.startswith("trabajo/") and EDITABLE.fullmatch(name[8:]))


def archive(attempt: Path) -> dict:
    attempt = attempt.resolve()
    entries = {}
    for file in attempt.rglob("*"):
        name = file.relative_to(attempt).as_posix()
        if accept(name) and file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(attempt):
            entries[name] = file.stat().st_size
    validate(entries)
    return entries


def validate(entries: dict):
    if not isinstance(entries, dict) or len(entries) > 1400:
        raise ValueError("Paquete no válido.")
    if any(not accept(k) or type(n) is not int or n < 0 or n > 48 * 1024 * 1024 for k, n in entries.items()):
        raise ValueError("Documento no admitido.")
    if any(n > 2 * 1024 * 1024 for k, n in entries.items() if k.startswith("trabajo/media/")):
        raise ValueError("Vista previa demasiado grande.")
    if sum(entries.values()) > MAX_PACKAGE:
        raise ValueError("Las evidencias superan el límite del paquete.")
