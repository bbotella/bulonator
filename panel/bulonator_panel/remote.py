"""Trabajador del Mac. Solo mantiene un enlace SSH saliente al servidor de la bandeja."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import os
import re
import signal
import tempfile
from pathlib import Path

from . import engine
from .config import DEFAULT_PLAN, DEFAULT_PORT, MAX_FILE, PLANS, Pause, Settings
from .continuation import validate_seed
from .payload import make_input
from .profile import env
from .wire import BLOCK, MAX_LINE, VERSION, archive, encode
from .worker import lock, process

log = logging.getLogger("bulonator.mac")


class Link:
    """Adaptador del trabajador. El único estado duradero pertenece al servidor."""

    def __init__(self, cfg, pipe):
        self.cfg, self.pipe = cfg, pipe
        self.health = {"engine": "Por comprobar", "audio": cfg.voice.is_file(), "browser": cfg.browser.is_dir()}
        self.phase = self.version = self.result = None
        self.state = "trabajando"
        self.root = None
        self.lookup = None

    async def has_match(self, job, lookup):
        # Solo vuelve un sí o un no. El modelo nunca recibe casos de la bandeja.
        future = asyncio.get_running_loop().create_future()
        self.lookup = (lookup, future)
        try:
            return await future
        finally:
            self.lookup = None

    def engine(self, value):
        self.health["engine"] = value

    def progress(self, job, phase, version=None):
        self.phase = phase
        if version:
            self.version = version

    def attempt_dir(self, job):
        return self.root / f"intento-{job['attempt']}"

    def resume_dir(self, job):
        return self.root / "base"

    def get(self, key):
        return {"state": self.state}

    def finish(self, job, state, detail="", report=None):
        self.result = {"state": state, "detail": detail}

    async def read(self):
        async with asyncio.timeout(45):
            line = await self.pipe.stdout.readline()
        if not line or len(line) > MAX_LINE:
            raise ConnectionError()
        return json.loads(line)

    async def send(self, op, job=None, **data):
        msg = {"op": op, "worker": self.health, **data}
        if job:
            msg.update(id=job["id"], attempt=job["attempt"])
        self.pipe.stdin.write(encode(msg))
        await self.pipe.stdin.drain()

    async def inputs(self, job):
        payload = job["input"]
        if not re.fullmatch(r"[a-f0-9]{32}", job["id"]) or type(job["attempt"]) is not int:
            raise ValueError("Identificador de trabajo no válido.")
        make_input(payload["text"], payload["url"], payload["context"], payload["files"])
        folder = self.root / "entrada"
        folder.mkdir(mode=0o700)
        for i, item in enumerate(payload["files"], 1):
            if (
                not re.fullmatch(rf"m{i}\.[a-z0-9]{{2,5}}", item["name"])
                or type(item["size"]) is not int
                or not 1 <= item["size"] <= MAX_FILE
            ):
                raise ValueError("Adjunto no válido.")
            size = item["size"]
            with (folder / item["name"]).open("xb") as file:
                while size:
                    chunk = await self.pipe.stdout.readexactly(min(size, BLOCK))
                    file.write(chunk)
                    size -= len(chunk)
        if "resume" in job:
            validate_seed(job["resume"])
            for name, info in job["resume"]["files"].items():
                dest = self.resume_dir(job) / name
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with dest.open("xb") as file:
                    file.write(await self.pipe.stdout.readexactly(info["size"]))

    async def cycle(self):
        await self.send("claim")
        job = (await self.read())["job"]
        if not job:
            return False
        self.state, self.result, self.phase, self.version = "trabajando", None, None, None
        with tempfile.TemporaryDirectory(dir=self.cfg.data, prefix=".trabajo-") as work:
            self.root = Path(work)
            async with asyncio.timeout(160):
                await self.inputs(job)
            task = asyncio.create_task(process(self, job))
            try:
                while not task.done():
                    await asyncio.wait([task], timeout=0.9)
                    lookup = self.lookup
                    await self.send(
                        "tick",
                        job,
                        phase=self.phase,
                        version=self.version,
                        lookup=lookup[0] if lookup else None,
                    )
                    self.phase = self.version = None
                    response = await self.read()
                    self.state = response["state"]
                    if lookup and not lookup[1].done():
                        lookup[1].set_result(response["match"])
                await task
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            async with asyncio.timeout(185):
                directory = self.attempt_dir(job)
                try:
                    files = archive(directory)
                except ValueError:
                    files = {}
                    self.finish(job, "revision", "Las evidencias superan el límite de conservación.")
                await self.send("finish", job, files=files, **self.result)
                for name in files:
                    with (directory / name).open("rb") as file:
                        while chunk := file.read(BLOCK):
                            self.pipe.stdin.write(chunk)
                            await self.pipe.stdin.drain()
                if "finished" not in await self.read():
                    raise ConnectionError()
        return True

    async def start(self):
        config = await self.read()
        if (
            config["version"] != VERSION
            or config["plan"] != self.cfg.plan
            or config.get("model") != self.cfg.model
        ):
            raise ValueError("Revisa la versión, el plan y el modelo del servidor y el trabajador.")
        try:
            self.engine(await engine.session(self.cfg, self.cfg.data))
        except Pause:
            self.engine("Revisar sesión")
        while True:
            if not await self.cycle():
                await asyncio.sleep(4)


def ssh(cfg: Settings, host: str, control: str, container: str = "bulonator-panel"):
    # OpenSSH compone la orden remota como texto. Solo se admite un nombre de contenedor.
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", container):
        raise ValueError("Nombre de contenedor no válido.")
    if (
        not re.fullmatch(r"[\w.]+@[a-zA-Z0-9.-]+", host)
        or not re.fullmatch(r"/[a-zA-Z0-9_./-]+/mac\.sock", control)
        or ".." in control
    ):
        raise ValueError("El destino debe tener el formato usuario@equipo y el socket debe ser absoluto.")
    args = ["/usr/bin/ssh", "-T", "-a", "-x"]
    for option in (
        "BatchMode=yes",
        "StrictHostKeyChecking=yes",
        "UpdateHostKeys=no",
        "ExitOnForwardFailure=yes",
        "ServerAliveInterval=12",
        "ServerAliveCountMax=2",
        "ConnectTimeout=10",
        "ControlMaster=no",
        "ControlPath=none",
        "PermitLocalCommand=no",
        "PasswordAuthentication=no",
        "KbdInteractiveAuthentication=no",
    ):
        args.extend(("-o", option))
    return args + [
        "-L",
        f"127.0.0.1:{cfg.port}:{control}",
        host,
        "docker",
        "exec",
        "-i",
        container,
        "python",
        "-u",
        "-B",
        "-m",
        "bulonator_panel.channel",
    ]


async def run(cfg: Settings, args: list):
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, asyncio.current_task().cancel)
    proc = await asyncio.create_subprocess_exec(
        *args,
        env=env(),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=MAX_LINE,
    )
    try:
        await Link(cfg, proc).start()
    finally:
        if proc.returncode is None:
            proc.stdin.close()
            with contextlib.suppress(ProcessLookupError):
                proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5)
            except TimeoutError:
                proc.kill()
                await proc.wait()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Trabajador SSH de Bulonator")
    parser.add_argument(
        "--datos", type=Path, default=Path.home() / "Library" / "Application Support" / "Bulonator"
    )
    parser.add_argument("--puerto", type=int, default=DEFAULT_PORT)
    parser.add_argument("--plan", default=DEFAULT_PLAN, choices=PLANS)
    parser.add_argument("--claude", default="claude")
    parser.add_argument("--destino", required=True)
    parser.add_argument("--socket", required=True)
    parser.add_argument("--contenedor", default="bulonator-panel")
    opt = parser.parse_args()
    cfg = Settings(opt.datos.expanduser().absolute(), port=opt.puerto, plan=opt.plan, claude=opt.claude)
    with lock(cfg.data):
        # Solo podrán quedar directorios propios de un trabajador interrumpido.
        import shutil

        for path in cfg.data.glob(".trabajo-*"):
            if path.is_dir() and not path.is_symlink() and re.fullmatch(r"\.trabajo-[a-z0-9_]{8}", path.name):
                shutil.rmtree(path)
        try:
            asyncio.run(run(cfg, ssh(cfg, opt.destino, opt.socket, opt.contenedor)))
        except asyncio.CancelledError:
            pass
        except (OSError, ValueError, TimeoutError, EOFError, KeyError) as error:
            log.error("Se ha interrumpido el canal con el panel (%s).", type(error).__name__)
            raise SystemExit(1) from None


if __name__ == "__main__":
    main()
