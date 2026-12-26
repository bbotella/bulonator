"""Instalación explícita de componentes locales. Nunca se descargan al recibir un caso."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

from .config import Settings

MODEL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin"
MODEL_HASH = "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"
SIZE = 487_601_967


def valid_model(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size != SIZE:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == MODEL_HASH


def install(cfg: Settings):
    cfg.voice.parent.mkdir(mode=0o700, exist_ok=True)
    if not valid_model(cfg.voice):
        print("Descargando Whisper small multilingüe…", flush=True)
        with tempfile.TemporaryDirectory(dir=cfg.voice.parent) as temp:
            path = Path(temp) / "modelo"
            with urlopen(MODEL, timeout=100) as stream, path.open("wb") as out:
                while data := stream.read(1024 * 1024):
                    out.write(data)
                    if out.tell() > SIZE:
                        raise ValueError("Tamaño del modelo incorrecto.")
            if not valid_model(path):
                raise ValueError("No se pudo verificar el modelo de Whisper.")
            path.replace(cfg.voice)
    print("Whisper verificado. Preparando Chromium…", flush=True)
    subprocess.run(
        [sys.executable, "-m", "playwright", "install", "--only-shell", "chromium"],
        env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(cfg.browser)},
        check=True,
    )
