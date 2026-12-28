"""Protocolo con la CLI oficial. No conserva prompts, conversaciones ni claves."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import signal
import sys
from pathlib import Path

from bulonator.nucleo.util import VERSION

from .bridge import tools_for
from .config import APP, PROJECT, Pause, Settings
from .editorial import stamp
from .profile import AGENTS, SKILL, agent_name, command, env, prefix

SESSION = "Abre Claude Code en el Mac y comprueba la sesión personal de la suscripción."
PERMISSION = "Claude Code no cargó el perfil limitado del panel. Revisa el diagnóstico en el Mac."
QUOTA = "Se ha alcanzado el límite de Claude. Comprueba Uso en Claude y reanuda la cola cuando vuelva a haber cuota."


def validate_session(data: dict, cfg: Settings):
    if (
        data.get("loggedIn") is not True
        or data.get("authMethod") != "claude.ai"
        or data.get("apiProvider") != "firstParty"
        or data.get("subscriptionType") != cfg.plan
        or data.get("apiKeySource") not in (None, "", "none")
    ):
        raise Pause("sesion", SESSION)


def failure(text: str):
    value = text.lower()
    if any(
        v in value
        for v in (
            "rate_limit",
            "rate limit",
            "usage limit",
            "out of extra usage",
            "credit balance",
            "hit your limit",
            "hit your session",
            "quota",
            "429",
            "out of credits",
            "weekly limit",
            "out of usage",
            "límite de uso",
        )
    ):
        raise Pause("cuota", QUOTA)
    if any(v in value for v in ("not logged in", "authenticat", "oauth", "401", "api key", "/login")):
        raise Pause("sesion", SESSION)
    if any(v in value for v in ("permission", "access denied", "not allowed", "forbidden", "403")):
        raise Pause("permisos", PERMISSION)
    raise Pause("error", "Claude Code no terminó la ejecución. El intento se ha conservado para revisión.")


class Stream:
    def __init__(self, number=0, probe=False, update=None, *, expected_model=""):
        self.expected_model = expected_model
        self.audit = bool(number)
        self.probe = probe
        self.update = update or (lambda *a: None)
        self.initialized = self.done = False
        self.roles, self.receipts = set(), set()
        self.images = set()
        self.pending = {}
        self.tools = {}
        self.model = self.version = ""
        self.observed: dict[str, set[str]] = {}
        self.usage = {}
        self.started = stamp()
        self.phase = ""

    def init(self, event):
        if event.get("apiKeySource") != "none":
            raise Pause("sesion", SESSION)
        tools = set(event.get("tools", []))
        if "Task" in tools:
            tools.discard("Task")
            tools.add("Agent")
        expected = set(tools_for(self.audit))
        if not self.audit:
            expected.update(("Agent", "WebSearch", "Skill"))
        servers = event.get("mcp_servers", [])
        extra = [p for p in event.get("plugins", []) if p.get("source") != f"{p.get('name')}@builtin"]
        if (
            tools != expected
            or event.get("permissionMode") != "dontAsk"
            or len(servers) != 1
            or servers[0].get("name") != "bulonator"
            or servers[0].get("status") != "connected"
            or event.get("plugin_errors")
            or len(extra) != 1
            or extra[0].get("source") != "bulonator@inline"
            or extra[0].get("name") != "bulonator"
            or extra[0].get("version") != VERSION
            or SKILL not in event.get("slash_commands", [])
            or not all(agent_name(role) in event.get("agents", []) for role in AGENTS)
        ):
            raise Pause("permisos", PERMISSION)
        self.version = event.get("claude_code_version", "")
        self.model = event.get("model", "")
        if not self.version or not self.model:
            raise Pause("permisos", PERMISSION)
        self.check_model(self.model)
        self.initialized = True
        self.update(
            "Revisando el informe" if self.audit else "Revisando el material",
            f"Bulonator {VERSION} · Claude Code {self.version} · {self.model}",
        )

    def check_model(self, model):
        if self.expected_model and model.removesuffix("[1m]") != self.expected_model.removesuffix("[1m]"):
            raise Pause("permisos", "Claude Code no activó el modelo elegido. Comprueba la versión y el plan.")

    def use(self, event, block):
        name = block["name"].removeprefix("mcp__bulonator__")
        info = block.get("input") or {}
        role = ""
        phase = ""
        if name in ("Task", "Agent"):
            role = next((r for r in AGENTS if info.get("subagent_type") == agent_name(r)), "")
            if not role or role == "auditor" or self.audit or event.get("parent_tool_use_id"):
                raise Pause("permisos", "El perfil solicitó un agente no autorizado para esta fase.")
            phase = {
                "captura": "Identificando qué se afirma",
                "verificador": "Contrastando las afirmaciones",
                "origen": "Buscando el origen",
                "multimedia": "Comprobando el material multimedia",
            }[role]
        elif name == "guardar" and info.get("nombre") in ("informe.md", "publicacion.md"):
            phase = "Redactando el informe"
        elif name == "validar" and not self.audit:
            phase = "Comprobando citas y documentos"
        elif name in ("WebSearch", "leer"):
            phase = "Comprobando de nuevo las fuentes" if self.audit else "Contrastando fuentes"
        if phase and self.phase != phase:
            self.phase = phase
            self.update(phase)
        self.tools[name] = self.tools.get(name, 0) + 1
        self.pending[block["id"]] = (name, role, info.get("nombre") if name == "ver_imagen" else None)

    def returned(self, event, block):
        name, role, image = self.pending.pop(block.get("tool_use_id"), ("", "", None))
        if block.get("is_error"):
            return
        if role:
            self.roles.add(role)
        if (
            image
            and self.audit
            and not event.get("parent_tool_use_id")
            and re.fullmatch(r"media/(M\d+/(imagen|resumen|fotograma-\d+)|vista-[AB][1-6])\.jpg", image)
        ):
            self.images.add(image)
        if self.audit and not event.get("parent_tool_use_id") and name in ("leer", "dictaminar"):
            self.receipts.update(re.findall(r"prueba_([0-9a-f]{32})\b", json.dumps(block.get("content"))))

    def event(self, obj: dict):
        kind = obj.get("type")
        if kind == "system" and obj.get("subtype") == "init":
            self.init(obj)
        elif kind == "rate_limit_event" and obj.get("rate_limit_info", {}).get("status") == "rejected":
            raise Pause("cuota", QUOTA)
        elif kind == "result":
            if obj.get("is_error") or obj.get("subtype") != "success":
                failure(str(obj.get("result")) + str(obj.get("errors", [])))
            if obj.get("permission_denials"):
                raise Pause("permisos", "Se ha denegado una herramienta de Claude Code. Revisa el perfil.")
            self.done = True
            usage = obj.get("usage") or {}
            self.usage = {
                k: int(usage.get(k, 0) or 0)
                for k in (
                    "input_tokens",
                    "output_tokens",
                    "cache_read_input_tokens",
                    "cache_creation_input_tokens",
                )
            }
        elif kind in ("assistant", "user"):
            if obj.get("error"):
                failure(str(obj["error"]) + str(obj.get("message", {}).get("content", "")))
            # La CLI también emite avisos sintéticos sin una llamada al modelo.
            if (
                kind == "assistant"
                and (model := (obj.get("message") or {}).get("model"))
                and model != "<synthetic>"
            ):
                self.check_model(model)
                parent = obj.get("parent_tool_use_id")
                role = self.pending.get(parent, ("", "", None))[1] if parent else ""
                self.observed.setdefault(role or ("agente" if parent else "principal"), set()).add(model)
            for block in (obj.get("message") or {}).get("content") or []:
                if isinstance(block, dict):
                    if block.get("type") == "tool_use":
                        self.use(obj, block)
                    elif block.get("type") == "tool_result":
                        self.returned(obj, block)

    def summary(self):
        return {
            "inicio": self.started,
            "fin": stamp(),
            "cli": self.version,
            "modelo": self.model,
            "modelos_observados": {key: sorted(models) for key, models in self.observed.items()},
            "auditoria": self.audit,
            "diagnostico": self.probe,
            "herramientas": self.tools,
            "agentes": sorted(self.roles),
            "imagenes": sorted(self.images),
            "uso": self.usage,
            "terminado": self.done,
            "recibos": sorted(self.receipts),
        }


async def run(args: list, cwd: Path, events=None) -> tuple[int, bytes]:
    """La cancelación del trabajador alcanza a Claude Code, MCP y sus procesos auxiliares."""
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-B",
        str(APP / "supervise.py"),
        str(os.getpid()),
        *args,
        cwd=cwd,
        env=env(),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        start_new_session=True,
        limit=8 * 1024 * 1024,
    )
    output = bytearray()
    try:
        if events:
            async for line in proc.stdout:
                try:
                    obj = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                if isinstance(obj, dict):
                    events.event(obj)
        else:
            while chunk := await proc.stdout.read(65536):
                if len(output) < 65536:
                    output.extend(chunk)
        return await proc.wait(), bytes(output)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)
            await asyncio.sleep(0.35)
            os.killpg(proc.pid, signal.SIGKILL)
        if proc.returncode is None:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(proc.communicate(), timeout=3)


async def session(cfg: Settings, cwd: Path):
    if not cfg.binary:
        raise Pause("sesion", "No se encuentra el cliente oficial de Claude Code en el Mac.")
    try:
        async with asyncio.timeout(25):
            code, out = await run(prefix(cfg) + ["auth", "status", "--json"], cwd)
            data = json.loads(out)
            if code or not isinstance(data, dict):
                raise ValueError()
            validate_session(data, cfg)
    except (TimeoutError, ValueError, OSError):
        raise Pause("sesion", SESSION) from None
    return "Claude " + cfg.plan.capitalize()


async def invoke(cfg: Settings, attempt: Path, number=0, *, fix=False, probe=False, update=None):
    work = attempt / "trabajo"
    await session(cfg, work)
    stream = Stream(number, probe, update, expected_model=cfg.model)
    try:
        code, _ = await run(command(cfg, attempt, number, fix, probe), work, stream)
        if code or not (stream.initialized and stream.done):
            raise Pause(
                "permisos" if not stream.initialized else "error",
                PERMISSION if not stream.initialized else "Claude Code acabó sin entregar el resultado.",
            )
        return stream
    finally:
        with (attempt / "actividad.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(stream.summary(), ensure_ascii=False) + "\n")


async def prepare(cfg: Settings, attempt: Path):
    args = [
        sys.executable,
        "-B",
        "-m",
        "bulonator_panel.intake",
        str(attempt),
        str(cfg.voice),
        str(cfg.browser),
    ]
    code, stdout = await run(args, PROJECT)
    if code == 2:
        try:
            failure_data = json.loads(stdout.splitlines()[-1])
            if failure_data["state"] == "contexto":
                raise Pause("contexto", failure_data["message"])
        except (ValueError, IndexError, KeyError):
            pass
    if code or not (attempt / "trabajo" / "captura.json").is_file():
        raise Pause("error", "No se pudo preparar el material. Revisa el archivo o el enlace.")
