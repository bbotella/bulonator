"""Copia versionada del trabajador y LaunchAgent. No modifica una instalación en uso."""

from __future__ import annotations

import argparse
import getpass
import os
import plistlib
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LABEL = "org.bulonator.trabajador"
DATA = Path.home() / "Library/Application Support/Bulonator"


def prepare(
    data: Path,
    version: str,
    host: str,
    control: str,
    claude: str,
    python: str,
    plan: str,
    port: int,
    container: str,
):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", container):
        raise ValueError("Nombre de contenedor no válido.")
    if not 1024 <= port <= 65535 or port == 8001:
        raise ValueError("Puerto de administración no válido.")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,48}", version):
        raise ValueError("Nombre de versión no válido.")
    if (
        not re.fullmatch(r"[\w.]+@[a-zA-Z0-9.-]+", host)
        or not re.fullmatch(r"/[a-zA-Z0-9_./-]+/mac\.sock", control)
        or ".." in control
    ):
        raise ValueError("Comprueba el destino SSH y la ruta del socket.")
    if data.is_symlink() or data.resolve().is_relative_to(ROOT):
        raise ValueError("Elige una carpeta privada fuera del repositorio.")
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    if data.stat().st_mode & 0o077 or data.stat().st_uid != os.getuid():
        raise ValueError("La carpeta de datos debe ser privada y de tu propiedad.")
    binary = shutil.which(claude)
    if not binary:
        raise ValueError("Falta Claude Code.")
    release = data / "releases" / version
    release.mkdir(mode=0o700, parents=True, exist_ok=False)
    files = [
        "pyproject.toml",
        "LICENSE",
        "docs/pypi/bulonator-nucleo.md",
        "panel/pyproject.toml",
        "panel/uv.lock",
        "panel/bulonator_panel/ocr.swift",
    ]
    for folder, pattern in (
        ("src/bulonator", "**/*.py"),
        ("agents", "*.md"),
        ("skills/bulonator/references", "*"),
        ("skills/bulonator/templates", "*"),
        ("panel/bulonator_panel", "*.py"),
    ):
        files += [
            str(p.relative_to(ROOT))
            for p in (ROOT / folder).glob(pattern)
            if p.is_file() and p.suffix in (".py", ".md", ".json") and not p.is_symlink()
        ]
    for name in files:
        dest = release / name
        dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    work = release / "panel"
    if shutil.which("swiftc"):
        source = work / "bulonator_panel" / "ocr.swift"
        subprocess.run(["swiftc", str(source), "-o", str(source.with_suffix(""))], check=True)
    subprocess.run(
        ["uv", "sync", "--locked", "--no-dev", "--extra", "audio", "--python", python], cwd=work, check=True
    )
    user = getpass.getuser()
    plist = {
        "Label": LABEL,
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 20,
        "ExitTimeOut": 15,
        "Umask": 0o077,
        "WorkingDirectory": str(work),
        "ProgramArguments": [
            str(work / ".venv/bin/python"),
            "-B",
            "-m",
            "bulonator_panel.remote",
            "--destino",
            host,
            "--socket",
            control,
            "--datos",
            str(data),
            "--claude",
            binary,
            "--plan",
            plan,
            "--puerto",
            str(port),
            "--contenedor",
            container,
        ],
        "EnvironmentVariables": {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "LANG": "en_US.UTF-8",
            "HOME": str(Path.home()),
            "LOGNAME": user,
            "USER": user,
            "TERM": "dumb",
            "SHELL": "/bin/zsh",
        },
        "StandardErrorPath": str(data / "trabajador.log"),
    }
    out = release / (LABEL + ".plist")
    with out.open("xb") as file:
        plistlib.dump(plist, file)
    print(out)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--destino", required=True)
    parser.add_argument("--socket", required=True)
    parser.add_argument("--plan", required=True, choices=("pro", "max", "ultra"))
    parser.add_argument("--puerto", type=int, default=8000)
    parser.add_argument("--contenedor", default="bulonator-panel")
    parser.add_argument("--datos", default=DATA, type=Path)
    parser.add_argument("--claude", default="claude")
    parser.add_argument("--python", default="python3.13")
    args = parser.parse_args()
    prepare(
        args.datos.expanduser().absolute(),
        args.version,
        args.destino,
        args.socket,
        args.claude,
        args.python,
        args.plan,
        args.puerto,
        args.contenedor,
    )
