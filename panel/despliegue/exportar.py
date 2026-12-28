"""Genera en una carpeta nueva el contexto de la web para Docker Compose."""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
ROOT = PROJECT.parent
MODULES = (
    "__init__",
    "access",
    "answers",
    "artwork",
    "channel",
    "config",
    "continuation",
    "editorial",
    "evidence",
    "hub",
    "inspection",
    "network",
    "payload",
    "printout",
    "recall",
    "server",
    "store",
    "views",
    "wire",
)


def export(out: Path):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in ("docker-compose.yml", "Dockerfile", ".dockerignore", "README.md"):
        shutil.copyfile(HERE / name, out / name)
    shutil.copyfile(ROOT / "LICENSE", out / "LICENSE")
    files = [ROOT / "skills/bulonator/references/reglas.json"]
    files += list((ROOT / "src/bulonator").rglob("*.py"))
    app = PROJECT / "bulonator_panel"
    files += [app / f"{module}.py" for module in MODULES]
    files += [
        app / "web" / name
        for name in (
            "index.html",
            "app.css",
            "icon.svg",
            "icon.png",
            "manifest.webmanifest",
            "app.js",
            "compose.js",
            "reports.js",
            "followup.js",
            "ui.js",
        )
    ]
    for path in files:
        dest = out / path.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    requirements = subprocess.check_output(
        [
            "uv",
            "export",
            "--no-header",
            "--locked",
            "--no-default-groups",
            "--no-emit-local",
            "--prune",
            "mcp",
            "--prune",
            "playwright",
            "--prune",
            "yt-dlp",
            "--prune",
            "pywhispercpp",
            "--format",
            "requirements.txt",
        ],
        cwd=PROJECT,
    )
    (out / "requirements.txt").write_bytes(requirements)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destino", type=Path)
    export(parser.parse_args().destino.resolve())
