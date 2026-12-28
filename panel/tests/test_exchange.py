import asyncio
import json
import secrets
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import approve, decide, draft, finished, new_store, submit

from bulonator_panel.config import PROJECT, Settings
from bulonator_panel.continuation import restore
from bulonator_panel.editorial import complete
from bulonator_panel.evidence import previous_report
from bulonator_panel.payload import make_input, read_json, write_json
from bulonator_panel.recall import query
from bulonator_panel.remote import Link, ssh
from bulonator_panel.views import current_report, detail, verified
from bulonator_panel.wire import MAX_LINE, VERSION, archive, validate


class Exchange(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.store = new_store(base)
        self.store.toggle(True)
        self.cfg = Settings(base / "mac")
        code = (
            "import sys; from pathlib import Path; from bulonator_panel.channel import channel, Store;"
            "from bulonator_panel.config import Settings; channel(Store(Settings(Path(sys.argv[1]))))"
        )
        self.proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-B",
            "-u",
            "-c",
            code,
            str(self.store.cfg.data),
            cwd=PROJECT,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            limit=MAX_LINE,
        )
        self.addAsyncCleanup(self.stop)
        self.link = Link(self.cfg, self.proc)
        handshake = await self.link.read()
        self.assertEqual(handshake, {"version": VERSION, "plan": self.cfg.plan, "model": self.cfg.model})

    async def stop(self):
        self.proc.stdin.close()
        await asyncio.wait_for(self.proc.wait(), 6)

    async def test_roundtrip(self):
        self.assertFalse(await self.link.cycle())
        self.assertTrue(self.store.presence()["online"])
        key = submit(self.store)

        async def run(link, job):
            case = draft(link.attempt_dir(job), job["input"])
            audit, ids = approve(case)
            complete(case, audit, ids, {})
            link.finish(job, "listo")

        with patch("bulonator_panel.remote.process", run):
            self.assertTrue(await self.link.cycle())
        self.assertEqual(self.store.get(key)["state"], "listo")
        answer = verified(self.store, self.store.get(key), 1)
        self.assertTrue(answer["respuesta"])
        self.assertFalse(list(self.cfg.data.glob(".trabajo-*")))

    async def test_match_does_not_send_the_prior_report_back_to_worker(self):
        source, _ = finished(self.store, text="Este libro se publicó el ocho de enero en Sevilla.")
        key = submit(self.store, "Este libro se publicó el ocho de enero en Sevilla.")

        async def run(link, job):
            case = draft(link.attempt_dir(job), job["input"])
            self.assertIs(await link.has_match(job, query(case)), True)
            self.assertNotIn(source, str(job))
            link.finish(job, "coincidencia")

        with patch("bulonator_panel.remote.process", run):
            self.assertTrue(await self.link.cycle())
        job = detail(self.store, key, None)
        self.assertEqual(job["matches"][0]["id"], source)
        self.assertIsNone(job["verdict"])
        self.assertIsNone(job["report"])
        self.store.delete(source)
        self.assertFalse(detail(self.store, key, None)["matches"])

    async def test_partial_and_resume_cross_the_real_channel(self):
        key = submit(self.store, "Lo que dice el cartel")

        async def first(link, job):
            case = draft(link.attempt_dir(job), job["input"])
            (case / "publicacion.md").write_text("BORRADOR")
            audit, ids = decide(case)
            complete(case, audit, ids, {})
            link.finish(job, "listo")

        with patch("bulonator_panel.remote.process", first):
            self.assertTrue(await self.link.cycle())
        job = detail(self.store, key, None)
        self.assertTrue(job["report"]["solo_informe"])
        self.assertNotIn("BORRADOR", str(job["report"]))
        self.store.retry(key, resume_from=1)
        self.assertFalse(detail(self.store, key, None)["historical"])
        historical = detail(self.store, key, 1)
        self.assertTrue(historical["historical"])
        self.assertTrue(historical["report"]["solo_informe"])

        async def finish(link, job):
            case = draft(link.attempt_dir(job), job["input"])
            publication = (case / "publicacion.md").read_text()
            restore(job["resume"], link.resume_dir(job), case)
            self.assertEqual((case / "publicacion.md").read_text(), "BORRADOR")
            self.assertFalse((case / "03-auditoria.md").exists())
            self.assertFalse((case.parent / "auditoria-1").exists())
            (case / "publicacion.md").write_text(publication)
            audit, ids = approve(case)
            activity = case.parent / "actividad.jsonl"
            records = [json.loads(line) for line in activity.read_text().splitlines()]
            records[0]["agentes"] = []
            activity.write_text("".join(json.dumps(r) + "\n" for r in records))
            complete(case, audit, ids, {})
            link.finish(job, "listo")

        with patch("bulonator_panel.remote.process", finish):
            self.assertTrue(await self.link.cycle())
        self.assertEqual(len(detail(self.store, key, None)["report"]["respuestas"]), 3)
        self.assertTrue(detail(self.store, key, 1)["report"]["solo_informe"])
        self.assertEqual(detail(self.store, key, None)["history"][0]["resumed_from"], 1)

    async def test_followup_crosses_channel_without_private_input(self):
        parent, _ = finished(self.store, text="Material anterior privado")
        payload = make_input("Objeto la conclusión", "", "", [])
        payload["previous"] = previous_report(*current_report(self.store, parent, 1))
        with tempfile.TemporaryDirectory(dir=self.store.cfg.data) as folder:
            key = self.store.submit(secrets.token_hex(16), payload, Path(folder), parent=(parent, 1))

        async def run(link, job):
            self.assertEqual(job["input"], payload)
            self.assertNotIn("Material anterior privado", str(job["input"]))
            case = draft(link.attempt_dir(job), job["input"])
            cap = read_json(case / "captura.json")
            cap["verificacion_anterior"] = job["input"]["previous"]
            write_json(case / "captura.json", cap)
            audit, ids = approve(case)
            complete(case, audit, ids, {})
            link.finish(job, "listo")

        with patch("bulonator_panel.remote.process", run):
            self.assertTrue(await self.link.cycle())
        result = detail(self.store, key, None)
        self.assertEqual(result["state"], "listo")
        self.assertEqual(result["thread"]["parent"]["id"], parent)
        self.assertTrue(result["evidence"])

    async def test_transport_refuses_mismatched_results(self):
        async def run(link, job):
            case = draft(link.attempt_dir(job), job["input"])
            audit, ids = approve(case)
            complete(case, audit, ids, {})
            file = case / "resultado.json"
            data = read_json(file)
            data["publicaciones"]["mensajeria"] = "Texto cambiado tras la auditoría"
            file.write_text(json.dumps(data))
            link.finish(job, "listo")

        key = submit(self.store)
        with patch("bulonator_panel.remote.process", run):
            self.assertTrue(await self.link.cycle())
        self.assertEqual(self.store.get(key)["state"], "revision")
        self.assertIsNone(self.store.report(key, 1))

    async def test_binary_attachment_and_context(self):
        data = b"\xff\xd8\xff" + bytes(range(256)) * 3137
        with tempfile.TemporaryDirectory(dir=self.store.cfg.data) as folder:
            p = Path(folder)
            (p / "m1.jpg").write_bytes(data)
            payload = make_input(
                "leyenda", "", "contexto", [{"size": len(data), "name": "m1.jpg", "kind": "Imagen"}]
            )
            key = self.store.submit(secrets.token_hex(16), payload, p)

        async def run(link, job):
            self.assertEqual((link.root / "entrada/m1.jpg").read_bytes(), data)
            self.assertEqual(job["input"]["context"], "contexto")
            link.finish(job, "contexto", "¿En qué localidad?")

        with patch("bulonator_panel.remote.process", run):
            self.assertTrue(await self.link.cycle())
        self.assertEqual(self.store.get(key)["state"], "contexto")
        self.assertTrue(self.store.folder(key).joinpath("entrada/m1.jpg").is_file())
        self.assertFalse(list(self.cfg.data.glob(".trabajo-*")))

    async def test_lost_worker_interrupts_attempt_and_preserves_queue(self):
        key = submit(self.store)
        other = submit(self.store)
        await self.link.send("claim")
        self.assertEqual((await self.link.read())["job"]["id"], key)
        await self.stop()
        self.assertEqual(self.store.get(key)["state"], "interrumpido")
        self.assertEqual(self.store.get(other)["state"], "cola")
        self.assertFalse(self.store.presence()["online"])

    async def test_cancellation_and_remote_pause(self):
        key = submit(self.store)
        await self.link.send("claim")
        job = (await self.link.read())["job"]
        self.store.cancel(key)
        await self.link.send("tick", job)
        self.assertEqual((await self.link.read())["state"], "cancelando")
        await self.link.send("finish", job, state="cancelado", detail="", files={})
        self.assertEqual((await self.link.read())["finished"], "cancelado")
        other = submit(self.store)

        async def quota(link, job):
            link.finish(job, "cuota", "Cuota agotada")

        with patch("bulonator_panel.remote.process", quota):
            await self.link.cycle()
        self.assertEqual(self.store.get(other)["state"], "cuota")
        self.assertFalse(await self.link.cycle())

    async def test_daemon_never_sends_config_or_arbitrary_paths(self):
        attempt = self.cfg.data / "intento-1"
        attempt.mkdir()
        (attempt / "mcp-1.json").write_text("privado")
        (attempt / "actividad.jsonl").symlink_to(attempt / "mcp-1.json")
        self.assertEqual(archive(attempt), {})
        for name in (
            "../casos/entrada",
            "trabajo/../prueba",
            "/etc/passwd",
            "mcp-1.json",
            "trabajo/evidencias/x.py",
        ):
            with self.assertRaises(ValueError):
                validate({name: 1})
        with self.assertRaises(ValueError):
            validate({"trabajo/informe.md": 80 * 1024 * 1024})
        with self.assertRaises(ValueError):
            ssh(self.cfg, "destino;comando", "/a/mac.sock")

    def test_worker_accepts_only_a_container_name(self):
        args = (self.cfg, "usuario@host.example.org", "/srv/ejemplo/control/mac.sock")
        command = ssh(*args, "panel-prueba")
        self.assertIn(f"127.0.0.1:{self.cfg.port}:{args[2]}", command)
        self.assertEqual(command[command.index("-i") + 1], "panel-prueba")
        for value in ("", "-t", "otro contenedor", "panel;orden", "panel\norden", "../panel"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ssh(*args, value)
