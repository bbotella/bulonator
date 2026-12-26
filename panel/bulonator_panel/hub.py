"""Servicio del stack. No inicia Claude ni recibe credenciales del Mac."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import socket
import stat
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn

from .config import DEFAULT_PORT, Settings
from .server import application
from .store import Store

SOCKET = Path("/control/mac.sock")


def settings():
    return Settings(
        Path("/datos"),
        origin=os.environ["HOME_ORIGIN"],
        port=int(os.environ.get("ADMIN_PORT", DEFAULT_PORT)),
        plan=os.environ["CLAUDE_PLAN"],
    )


def healthcheck():
    cfg = settings()
    request = Request(f"http://127.0.0.1:{cfg.relay_port}/panel/estado", headers={"Host": cfg.public_host})
    with build_opener(ProxyHandler({})).open(request, timeout=4) as response:
        if json.load(response).get("role") != "pairing":
            raise RuntimeError("Respuesta inesperada del panel.")


class Listener(uvicorn.Server):
    def capture_signals(self):
        return contextlib.nullcontext()


def bind(app, sock: socket.socket):
    server = Listener(
        uvicorn.Config(
            app,
            access_log=False,
            proxy_headers=False,
            server_header=False,
            timeout_keep_alive=10,
            timeout_graceful_shutdown=6,
            limit_concurrency=30,
            log_level="warning",
            lifespan="off",
            ws="none",
        )
    )
    return server, asyncio.create_task(server.serve(sockets=[sock]))


async def prune(store):
    while True:
        await asyncio.to_thread(store.expire)
        await asyncio.sleep(1800)


async def serve(cfg: Settings, unix=SOCKET, address=None):
    store = Store(cfg)
    # Solo el usuario del servicio y su sesión SSH deben poder acceder al socket.
    if unix.parent.stat().st_mode & 0o077:
        raise RuntimeError("El directorio de control debe ser privado.")
    if unix.exists():
        if not stat.S_ISSOCK(unix.lstat().st_mode):
            raise RuntimeError("Ruta de control ocupada.")
        unix.unlink()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    with socket.socket(socket.AF_UNIX) as local, socket.socket() as public:
        local.bind(str(unix))
        unix.chmod(0o600)
        public.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        public.bind(address or ("0.0.0.0", cfg.relay_port))
        mac, a = bind(application(store, hub=True), local)
        web, b = bind(application(store, relay=True, hub=True), public)
        cleanup = asyncio.create_task(prune(store))
        shutdown = asyncio.create_task(stop.wait())
        try:
            done, _ = await asyncio.wait([a, b, shutdown, cleanup], return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            mac.should_exit = web.should_exit = True
            shutdown.cancel()
            cleanup.cancel()
            await asyncio.gather(a, b, cleanup, shutdown, return_exceptions=True)
            unix.unlink(missing_ok=True)


if __name__ == "__main__":
    os.umask(0o077)
    asyncio.run(serve(settings()))
