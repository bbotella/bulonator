"""Una publicación defectuosa no autoriza a rebajar una comprobación factual."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from helpers import REASON, SAMPLES, URL_BOE, URL_MONCLOA, approve, decide, draft, new_store, submit

from bulonator_panel import engine, profile
from bulonator_panel.channel import validate_delivery
from bulonator_panel.config import Pause
from bulonator_panel.continuation import material, restore, validate_seed
from bulonator_panel.editorial import Audit, check_draft, complete, read
from bulonator_panel.payload import read_json, write_json
from bulonator_panel.server import application
from bulonator_panel.store import Conflict
from bulonator_panel.views import detail
from bulonator_panel.wire import archive

LOCAL = "http://127.0.0.1:8000"


class ScopeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = new_store(Path(tmp.name))
        self.store.toggle(True)
        self.key = submit(self.store, "Material de prueba")
        self.job = self.store.claim()
        self.attempt = self.store.attempt_dir(self.job)
        self.case = draft(self.attempt, self.job["input"])
        self.pub = self.case / "publicacion.md"
        self.base = "/panel/casos/" + self.key
        self.client = TestClient(
            application(self.store, cloud=SimpleNamespace(hostname="panel.example.org")),
            base_url=LOCAL,
            client=("127.0.0.1", 9000),
            headers={"origin": LOCAL, "x-bulonator": "1"},
        )
        self.addCleanup(self.client.close)

    def test_explicit_report_is_private_even_if_message_has_no_url(self):
        self.pub.write_text("Texto-PENDIENTE")
        validation = check_draft(self.case)
        self.assertTrue(validation["informe_ok"])
        self.assertFalse(validation["ok"])
        with self.assertRaises(ValueError):
            Audit(self.case, 1).record("PALANTE", REASON)
        audit, ids = decide(self.case)
        result = complete(self.case, audit, ids, {})
        self.assertEqual(result["publicaciones"], {})
        self.assertNotIn("Texto-PENDIENTE", str(result))
        self.assertFalse(result["compartible"])
        self.assertIn("trabajo/veredicto.json", archive(self.attempt))
        self.assertNotIn("trabajo/resultado.json", archive(self.attempt))
        self.assertEqual(result, validate_delivery(self.attempt, self.job["input"]))
        self.store.finish(self.job, "listo", report=result)
        info = self.client.get(self.base)
        self.assertNotIn("Texto-PENDIENTE", info.text)
        self.assertEqual(info.json()["verdict"], "FALSO")
        self.assertTrue(info.json()["can_resume"])
        self.assertTrue(info.json()["report"]["solo_informe"])
        for attr in ("respuesta", "respuestas"):
            self.assertNotIn(attr, info.json()["report"])
        self.assertEqual(self.client.post(self.base + "/compartir", json={"attempt": 1}).status_code, 409)
        for file in ("tarjeta.png", "informe.pdf"):
            self.assertEqual(self.client.get(self.base + "/exportar/" + file + "?attempt=1").status_code, 409)
        self.assertEqual(self.store.shares(), [])
        path = self.attempt / "auditoria-1/dictamen.json"
        write_json(path, {**read_json(path), "alcance": "completo"})
        self.assertEqual(self.client.get(self.base).status_code, 409)

    def test_partial_does_not_skip_facts_sources_or_receipts(self):
        self.pub.write_text("Ver https://example.org/secundaria")
        audit = Audit(self.case, 1)
        for url, text in SAMPLES.items():
            if url != URL_BOE:
                audit.opened(url, {"texto": text})
        for choice in ("PALANTE", "CAMBIOS", "VETO"):
            with self.assertRaises(ValueError):
                audit.record(choice, REASON, scope="informe")
        proof = audit.opened(URL_BOE, {"texto": SAMPLES[URL_BOE]})
        self.assertNotIn("https://example.org/secundaria", audit.pending(facts=True))
        self.assertIn("https://example.org/secundaria", audit.pending())
        row = audit.record("PALANTE", REASON, scope="informe")
        with self.assertRaises(Pause):
            audit.verify({row["id"], proof["id"]})
        (self.case / "informe.md").write_text("El titular ha cambiado")
        self.assertFalse(check_draft(self.case)["informe_ok"])
        with self.assertRaises(Pause):
            audit.verify({row["id"], *row["aperturas"]})

    def test_no_message_or_unsafe_link_does_not_block_factual_checks(self):
        self.pub.unlink()
        self.assertTrue(check_draft(self.case)["informe_ok"])
        self.pub.write_text("Enlace http://127.0.0.1/falso")
        data = check_draft(self.case)
        self.assertTrue(data["informe_ok"])
        self.assertFalse(data["ok"])
        self.assertNotIn("127.0.0.1", str(data["reabrir"]))

    def test_versions_inherit_the_reopened_link_and_cannot_change(self):
        with self.pub.open("a") as out:
            out.write(
                "\n## Familiar\nHe mirado la noticia y no hay esa paga.\n## Directa\nEs falso. No se aprobó esa ayuda.\n"
            )
        data = check_draft(self.case)
        self.assertTrue(data["ok"], data["pendiente"])
        styles = data["respuestas"]
        self.assertIn("He mirado", styles["familiar"])
        self.assertIn("Es falso.", styles["directa"])
        self.assertTrue(all(URL_MONCLOA in v for v in styles.values()))
        self.assertTrue(styles["directa"].endswith("IA."))
        audit, ids = approve(self.case)
        self.store.finish(self.job, "listo", report=complete(self.case, audit, ids, {}))
        info = detail(self.store, self.key, None)
        self.assertEqual(info["report"]["respuestas"], styles)
        self.assertFalse(info["can_resume"])
        with self.pub.open("a") as out:
            out.write(" https://example.org/cambiado")
        self.assertFalse(check_draft(self.case)["ok"])
        with self.assertRaises(Conflict):
            detail(self.store, self.key, None)

    def test_continuation_moves_only_documents_and_preserves_input(self):
        decide(self.case, "CAMBIOS", "completo")
        self.store.finish(self.job, "revision")
        self.assertTrue(detail(self.store, self.key, None)["can_resume"])
        for bad in ({"attempt": 2}, {"attempt": 1, "context": "Otra entrada"}):
            self.assertIn(self.client.post(self.base + "/resolver", json=bad).status_code, (409, 422))
        self.assertEqual(self.client.post(self.base + "/resolver", json={"attempt": 1}).status_code, 200)
        self.assertEqual(self.client.post(self.base + "/resolver", json={"attempt": 1}).status_code, 409)
        new = self.store.claim()
        self.assertEqual(new["input"], self.job["input"])
        self.assertEqual(new["resume"]["origin"], 1)
        self.assertEqual(new["resume"]["roles"], ["captura", "origen", "verificador"])
        dest = self.store.attempt_dir(new) / "trabajo"
        (dest / "evidencias").mkdir(parents=True)
        cap = read_json(self.case / "captura.json")
        write_json(dest / "captura.json", {**cap, "texto": "un contenido distinto"})
        with self.assertRaises(Pause):
            restore(new["resume"], self.case, dest)
        write_json(dest / "captura.json", cap)
        restore(new["resume"], self.store.resume_dir(new), dest)
        self.assertEqual(read(dest, "informe.md"), read(self.case, "informe.md"))
        self.assertTrue((dest.parent / "pendientes.md").is_file())
        self.assertFalse((dest / "03-auditoria.md").exists())
        self.assertEqual(material(cap), new["resume"]["material"])
        self.assertFalse(Audit(dest, 1).proofs())
        self.assertFalse((dest / "evidencias/paginas").exists())
        self.assertFalse(check_draft(dest)["informe_ok"])
        for name in ("../escape", "resultado.json", "evidencias/paginas/indice.jsonl", "perfil/a.md"):
            with self.assertRaises(ValueError):
                validate_seed({**new["resume"], "files": {name: {"size": 12}}})
        self.pub.write_text("cambiado")
        with self.assertRaises(Pause):
            restore(new["resume"], self.case, dest)
        self.assertEqual(detail(self.store, self.key, None)["history"][0]["resumed_from"], 1)

    def test_no_resume_when_vetoed_or_missing_proof(self):
        decide(self.case, "VETO", "completo")
        self.store.finish(self.job, "revision")
        with self.assertRaises(Conflict):
            self.store.retry(self.key, resume_from=1)
        self.assertFalse(detail(self.store, self.key, None)["can_resume"])
        (self.attempt / "actividad.jsonl").write_text("")
        self.assertFalse(detail(self.store, self.key, None)["can_resume"])

    def test_exact_model_research_fix_audit_and_no_fallback(self):
        cfg = self.store.cfg
        for n, fix in ((0, False), (0, True), (1, False)):
            command = profile.command(cfg, self.attempt, n, fix=fix)
            self.assertEqual(command[command.index("--model") + 1], "claude-opus-5-6")
        plugin = profile.create_plugin(self.attempt)
        for path in (plugin / "agents").glob("*.md"):
            self.assertIn("model: inherit", path.read_text())
        stream = engine.Stream(expected_model=cfg.model)
        stream.check_model("claude-opus-5-6[1m]")
        stream.event({"type": "assistant", "message": {"model": cfg.model}})
        stream.event({"type": "assistant", "message": {"model": "<synthetic>"}})
        stream.use({}, {"name": "Agent", "id": "a", "input": {"subagent_type": profile.agent_name("captura")}})
        stream.event({"type": "assistant", "parent_tool_use_id": "a", "message": {"model": cfg.model}})
        self.assertEqual(
            stream.summary()["modelos_observados"], {"principal": [cfg.model], "captura": [cfg.model]}
        )
        with self.assertRaises(Pause):
            stream.event(
                {"type": "assistant", "parent_tool_use_id": "a", "message": {"model": "claude-opus-5-5"}}
            )
        self.assertNotIn("ANTHROPIC_API_KEY", profile.env())
