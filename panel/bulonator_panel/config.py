"""Configuración privada del propietario. Los casos no se guardan bajo la raíz de la web."""

from __future__ import annotations

import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

APP = Path(__file__).resolve().parent
PROJECT = APP.parent
DEFAULT_PORT = 8000
DEFAULT_RELAY_PORT = 8001
PLANS = ("pro", "max", "ultra")
DEFAULT_PLAN = PLANS[0]
DEFAULT_MODEL = "claude-opus-5-6"
MAX_FILE = 80 * 1024 * 1024
MAX_INPUT = MAX_FILE + 256 * 1024
MAX_FILES = 4
MAX_DURATION = 15 * 60
MAX_TEXT = 20_000
MAX_CONTEXT = 3_000
MAX_CASES = 15
RUN_SECONDS = 40 * 60
DAY = 86400
ACTIVE = ("trabajando", "cancelando")
WAITING = ("sesion", "cuota", "confirmacion", "permisos")
FINISHED = ("listo", "revision", "error", "cancelado", "interrumpido", "contexto", "coincidencia")


@dataclass(frozen=True)
class Settings:
    data: Path
    port: int = DEFAULT_PORT
    origin: str = ""
    claude: str = "claude"
    plan: str = DEFAULT_PLAN
    model: str = DEFAULT_MODEL
    timeout: int = RUN_SECONDS
    relay_port: int = DEFAULT_RELAY_PORT

    def __post_init__(self):
        if self.origin:
            url = urlsplit(self.origin)
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username is not None
                or self.origin != f"https://{url.netloc}"
                or url.netloc != url.netloc.lower()
            ):
                raise ValueError("Indica un origen HTTPS sin rutas ni credenciales.")
        if self.data.is_symlink() or self.data.resolve().is_relative_to(PROJECT.parent):
            raise ValueError("Elige una carpeta privada fuera del repositorio.")
        self.data.mkdir(parents=True, mode=0o700, exist_ok=True)
        if self.data.stat().st_uid != os.getuid() or stat.S_IMODE(self.data.stat().st_mode) & 0o077:
            raise ValueError("Los datos del panel necesitan una carpeta propia con permisos 700.")
        if self.plan not in PLANS:
            raise ValueError("El panel requiere un plan personal de Claude.")
        if (
            not 1024 <= self.port <= 65535
            or not 1024 <= self.relay_port <= 65535
            or self.relay_port == self.port
        ):
            raise ValueError("Puerto no válido.")

    @property
    def access(self):
        return self.data / "access.json"

    @property
    def hosts(self):
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    @property
    def public_host(self):
        return urlsplit(self.origin).netloc

    @property
    def binary(self):
        return shutil.which(self.claude)

    @property
    def voice(self):
        return self.data / "modelos" / "ggml-small.bin"

    @property
    def browser(self):
        return self.data / "navegadores"


class Pause(Exception):
    """Mensaje controlado que se puede enseñar al propietario."""

    def __init__(self, state: str, message: str):
        super().__init__(message)
        self.state = state
        self.message = message
