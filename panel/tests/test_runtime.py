"""Pruebas del contrato del cliente oficial y de la cola sin consumir la suscripción."""

import asyncio
import dataclasses
import os
import secrets
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import finished, new_store, submit

from bulonator_panel import engine, profile, worker
from bulonator_panel.config import DAY, Pause
from bulonator_panel.payload import make_input, write_json
from bulonator_panel.store import Conflict
from bulonator_panel.views import verified


class RuntimeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = new_store(self.root)
        self.cfg = self.store.cfg

    def test_only_confirmed_personal_subscription(self):
        session = {
            "loggedIn": True,
            "authMethod": "claude.ai",
            "apiProvider": "firstParty",
            "subscriptionType": self.cfg.plan,
            "apiKeySource": "none",
        }
        engine.validate_session(session, self.cfg)
        for override in (
            {"loggedIn": False},
            {"authMethod": "api_key"},
            {"apiProvider": "bedrock"},
            {"subscriptionType": "max"},
            {"apiKeySource": "ANTHROPIC_API_KEY"},
        ):
            with self.assertRaises(Pause) as cm:
                engine.validate_session({**session, **override}, self.cfg)
            self.assertEqual(cm.exception.state, "sesion")
        submit(self.store)
        self.assertIsNone(self.store.claim())
        with self.assertRaises(Conflict):
            self.store.resume()

    def test_clean_environment_and_independent_auditor(self):
        unwanted = {
            "ANTHROPIC_API_KEY",
            "ANTHROPIC_AUTH_TOKEN",
            "ANTHROPIC_BASE_URL",
            "CLAUDE_CODE_USE_BEDROCK",
            "CLAUDE_CODE_OAUTH_TOKEN",
            "CLAUDE_CONFIG_DIR",
            "AWS_PROFILE",
            "PYTHONPATH",
            "HTTP_PROXY",
            "GITHUB_TOKEN",
        }
        with patch.dict(os.environ, dict.fromkeys(unwanted, "example")):
            self.assertFalse(unwanted.intersection(profile.env()))
        audit = profile.command(self.cfg, self.root, 1)
        self.assertEqual(audit[audit.index("--tools") + 1], "")
        tools = audit[audit.index("--allowedTools") + 1].split(",")
        self.assertIn("mcp__bulonator__dictaminar", tools)
        self.assertNotIn("mcp__bulonator__guardar", tools)
        self.assertNotIn("Agent", tools)
        self.assertEqual(audit[audit.index("--agent") + 1], profile.agent_name("auditor"))
        research = profile.command(self.cfg, self.root, 0)
        self.assertNotIn("mcp__bulonator__dictaminar", research[research.index("--allowedTools") + 1])
        for cmd in (audit, research):
            for flag in ("--restricted", "--no-chrome", "--strict-mcp-config", "--no-session-persistence"):
                self.assertIn(flag, cmd)
            self.assertNotIn("--dangerously-skip-permissions", cmd)
            self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "dontAsk")

    def test_cli_must_load_exact_profile_and_report_denials(self):
        init = {
            "apiKeySource": "none",
            "permissionMode": "dontAsk",
            "mcp_servers": [{"name": "bulonator", "status": "connected"}],
            "plugins": [{"name": "bulonator", "source": "bulonator@inline", "version": engine.VERSION}],
            "tools": engine.tools_for(False) + ["Task", "WebSearch", "Skill"],
            "slash_commands": [profile.SKILL],
            "agents": [profile.agent_name(r) for r in profile.AGENTS],
            "model": "de-prueba",
            "claude_code_version": "de-prueba",
        }
        engine.Stream().init(init)
        for override in (
            {"apiKeySource": "env"},
            {"tools": init["tools"] + ["Bash"]},
            {"agents": []},
            {"mcp_servers": []},
            {"permissionMode": "default"},
            {"plugins": []},
            {"plugin_errors": ["e"]},
        ):
            with self.assertRaises(Pause):
                engine.Stream().init({**init, **override})
        with self.assertRaises(Pause) as cm:
            engine.Stream().event({"type": "result", "subtype": "success", "permission_denials": ["x"]})
        self.assertEqual(cm.exception.state, "permisos")

    def test_only_auditor_tool_results_count_as_receipts(self):
        key = secrets.token_hex(16)
        call = {"type": "tool_use", "id": "leer", "name": "mcp__bulonator__leer"}
        response = {"type": "tool_result", "tool_use_id": "leer", "content": "prueba_" + key}
        for audit, parent, error, expected in [
            (0, None, False, set()),
            (1, "otro", False, set()),
            (1, None, True, set()),
            (1, None, False, {key}),
        ]:
            stream = engine.Stream(audit)
            stream.event({"type": "assistant", "message": {"content": [call]}})
            stream.event(
                {
                    "type": "user",
                    "parent_tool_use_id": parent,
                    "message": {"content": [{**response, "is_error": error}]},
                }
            )
            self.assertEqual(stream.receipts, expected)
            self.assertEqual(stream.summary()["recibos"], sorted(expected))

    async def test_missing_municipality_stops_without_a_verdict(self):
        self.store.toggle(True)
        key = submit(self.store, "El lunes cambia la parada del autobús número cinco.")
        job = self.store.claim()
        calls = []

        async def mock_invoke(cfg, attempt, number=0, *, probe=False, **kwargs):
            calls.append((number, probe))
            if not probe:
                write_json(attempt / "pregunta.json", {"pregunta": "¿En qué municipio circula este aviso?"})
            return engine.Stream(number, probe)

        with (
            patch.object(engine, "session", return_value="Simulado"),
            patch.object(engine, "prepare"),
            patch.object(engine, "invoke", side_effect=mock_invoke),
        ):
            await worker.process(self.store, job)
        self.assertEqual(self.store.get(key)["state"], "contexto")
        self.assertIn("municipio", self.store.get(key)["detail"])
        self.assertIsNone(self.store.report(key, 1))
        self.assertEqual(calls, [(0, True), (1, True), (0, False)])
        self.store.retry(key, "El municipio es el de la nota aclaratoria")
        updated = self.store.claim()
        self.assertEqual(updated["input"]["text"], job["input"]["text"])
        self.assertNotEqual(updated["input"]["context"], job["input"]["context"])

    async def test_unavailable_session_stops_queue_until_manual_resume(self):
        for state in ("sesion", "cuota", "permisos"):
            self.store.toggle(True)
            key = submit(self.store)
            job = self.store.claim()
            with (
                patch.object(engine, "session", side_effect=Pause(state, "Comprobar el cliente.")),
                patch.object(engine, "invoke") as invoke,
            ):
                await worker.process(self.store, job)
                invoke.assert_not_awaited()
            self.assertEqual(self.store.get(key)["state"], state)
            self.assertEqual(self.store.status()["pause"], state)
            self.assertIsNone(self.store.claim())
            self.store.resume()
            self.assertEqual(self.store.claim()["attempt"], 2)
            self.store.finish(self.store.get(key), "cancelado")

    def test_quota_and_auth_events_are_not_retried(self):
        for message, state in [
            ("You've hit your session limit", "cuota"),
            ("HTTP 429", "cuota"),
            ("not logged in", "sesion"),
            ("Permission denied", "permisos"),
        ]:
            with self.assertRaises(Pause) as cm:
                engine.failure(message)
            self.assertEqual(cm.exception.state, state)
        with self.assertRaises(Pause) as cm:
            engine.Stream().event({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}})
        self.assertEqual(cm.exception.state, "cuota")

    async def test_timeout_and_user_cancellation_stop_attempt(self):
        self.store.toggle(True)
        for mode in ("timeout", "cancel"):
            key = submit(self.store)
            job = self.store.claim()
            stopped = asyncio.Event()
            entered = asyncio.Event()

            async def waiting(store, job, entered=entered, stopped=stopped):
                entered.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    stopped.set()

            self.store.cfg = dataclasses.replace(self.cfg, timeout=0.1 if mode == "timeout" else 3)
            with patch.object(worker, "investigate", waiting):
                task = asyncio.create_task(worker.process(self.store, job))
                await asyncio.wait_for(entered.wait(), 1)
                if mode == "cancel":
                    self.store.cancel(key)
                await asyncio.wait_for(task, 2)
            self.assertTrue(stopped.is_set())
            self.assertEqual(self.store.get(key)["state"], "interrumpido" if mode == "timeout" else "cancelado")
            self.assertIsNone(self.store.report(key, 1))

    async def test_cancel_stops_supervised_subprocess(self):
        pid = self.root / "proceso"
        code = (
            "from pathlib import Path; import os, sys, time; "
            "Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(20)"
        )
        task = asyncio.create_task(engine.run([sys.executable, "-B", "-c", code, str(pid)], self.root))
        try:
            async with asyncio.timeout(5):
                while not pid.is_file() or not pid.read_text():
                    await asyncio.sleep(0.02)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.assertTrue(task.cancelled())
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)

    def test_retry_retracts_shared_snapshot_and_keeps_history(self):
        key, _ = finished(self.store)
        sid = self.store.share(key, 1, verified(self.store, self.store.get(key), 1))
        self.store.retry(key, "Corrección del propietario")
        with self.assertRaises(KeyError):
            self.store.shared(sid)
        first = self.store.get(key)
        self.assertIsNone(first["verdict"])
        second = self.store.claim()
        self.assertEqual(second["attempt"], 2)
        self.assertIsNone(self.store.claim())
        self.store.finish(first, "listo", report={"titular": "Versión anterior"})
        self.assertEqual(self.store.get(key)["state"], "trabajando")
        self.store.recover()
        self.assertEqual(self.store.get(key)["state"], "interrumpido")
        self.assertEqual(
            [x["state"] for x in self.store.get(key, history=True)["history"]], ["interrumpido", "listo"]
        )

    def test_expiry_removes_files_and_later_reports_and_shares(self):
        key, _ = finished(self.store)
        self.store.share(key, 1, verified(self.store, self.store.get(key), 1))
        created = self.store.get(key)["created"]
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            sid = self.store.suggest(secrets.token_hex(16), make_input("Nota", "", "", []), Path(tmp))
        with patch("bulonator_panel.store.now", return_value=created + 8 * DAY):
            self.store.expire()
        self.assertFalse((self.store.inbox / sid).exists())
        self.assertFalse(self.store.suggestions())
        self.assertFalse((self.store.folder(key) / "entrada").exists())
        self.assertTrue(verified(self.store, self.store.get(key), 1)["respuesta"])
        with patch("bulonator_panel.store.now", return_value=created + 31 * DAY):
            self.store.expire()
        self.assertFalse(self.store.folder(key).exists())
        self.assertFalse(self.store.list())
        self.assertFalse(self.store.shares())
