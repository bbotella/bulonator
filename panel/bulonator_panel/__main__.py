"""Ejecutar desde panel/ con python -m bulonator_panel."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import socket
import tempfile
from pathlib import Path

import uvicorn

from . import assets, engine
from .config import DEFAULT_PLAN, DEFAULT_PORT, DEFAULT_RELAY_PORT, PLANS, Pause, Settings
from .payload import write_json
from .profile import create_plugin
from .server import application
from .store import Store
from .worker import lock, work

DEFAULT = Path.home() / "Library" / "Application Support" / "Bulonator"


async def diagnose(cfg: Settings):
    print("Whisper", "verificado" if assets.valid_model(cfg.voice) else "pendiente")
    print("Chromium", "instalado" if cfg.browser.is_dir() else "pendiente")
    with tempfile.TemporaryDirectory(dir=cfg.data) as directory:
        attempt = Path(directory)
        case = attempt / "trabajo"
        case.mkdir()
        write_json(case / "captura.json", {"mensaje": "Diagnóstico local", "media": []})
        create_plugin(attempt)
        print(await engine.session(cfg, case))
        for number, name in enumerate(("Investigación", "Auditoría")):
            async with asyncio.timeout(45):
                stream = await engine.invoke(cfg, attempt, number, probe=True)
                print(f"{name} · Claude Code {stream.version} · {stream.model} · MCP conectado")


class Local(uvicorn.Server):
    # La misma señal debe cerrar los dos puertos y al trabajador.
    def capture_signals(self):
        return contextlib.nullcontext()


def prepare_server(app, port):
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        proxy_headers=False,
        access_log=False,
        server_header=False,
        log_level="warning",
        ws="none",
        limit_concurrency=24,
        timeout_graceful_shutdown=6,
        timeout_keep_alive=10,
        lifespan="off",
    )
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    return Local(config), sock


async def serve(cfg: Settings):
    store = Store(cfg)
    servers = [prepare_server(application(store), cfg.port)]
    if cfg.origin or cfg.access.exists():
        servers.append(prepare_server(application(store, relay=True), cfg.relay_port))
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    running = [asyncio.create_task(s.serve(sockets=[socket_])) for s, socket_ in servers]
    worker = asyncio.create_task(work(store))
    stopping = asyncio.create_task(stop.wait())
    print(f"Bulonator · http://127.0.0.1:{cfg.port}", flush=True)
    try:
        done, _ = await asyncio.wait([*running, worker, stopping], return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for s, _ in servers:
            s.should_exit = True
        worker.cancel()
        stopping.cancel()
        await asyncio.gather(*running, worker, stopping, return_exceptions=True)
        for _, sock in servers:
            sock.close()


def main():
    os.umask(0o077)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s · %(message)s")
    parser = argparse.ArgumentParser(description="Bandeja privada de Bulonator")
    parser.add_argument("orden", choices=("servir", "diagnostico", "preparar"))
    parser.add_argument("--datos", type=Path, default=DEFAULT)
    parser.add_argument("--puerto", type=int, default=DEFAULT_PORT)
    parser.add_argument("--puerto-proxy", type=int, default=DEFAULT_RELAY_PORT)
    parser.add_argument("--origen", default="", help="Origen HTTPS de la red privada.")
    parser.add_argument("--claude", default="claude")
    parser.add_argument("--plan", default=DEFAULT_PLAN, choices=PLANS)
    args = parser.parse_args()
    cfg = Settings(
        args.datos.expanduser().absolute(),
        port=args.puerto,
        relay_port=args.puerto_proxy,
        origin=args.origen,
        claude=args.claude,
        plan=args.plan,
    )
    try:
        if args.orden == "preparar":
            assets.install(cfg)
        elif args.orden == "diagnostico":
            asyncio.run(diagnose(cfg))
        else:
            with lock(cfg.data):
                asyncio.run(serve(cfg))
    except Pause as pause:
        parser.exit(1, pause.message + "\n")


if __name__ == "__main__":
    main()
