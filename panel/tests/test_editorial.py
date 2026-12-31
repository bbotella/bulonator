"""Solo se entregan los documentos comprobados dentro del intento activo."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from helpers import REASON, SAMPLES, URL_BOE, approve, decide, draft, finished, new_store

from bulonator_panel.channel import validate_delivery
from bulonator_panel.config import Pause
from bulonator_panel.continuation import plan, required_roles
from bulonator_panel.editorial import Audit, check_draft, complete, read
from bulonator_panel.payload import make_input, read_json, write_json
from bulonator_panel.store import Conflict
from bulonator_panel.views import verified
from bulonator_panel.worker import verify_research


class EditorialTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.payload = make_input("Lo que me han enviado", "", "Pregunta aparte", [])
        self.attempt = self.root / "intento-1"
        self.case = draft(self.attempt, self.payload)

    def test_require_every_reopening_and_literal_quote(self):
        self.assertTrue(check_draft(self.case)["ok"])
        audit = Audit(self.case, 1)
        for url, text in SAMPLES.items():
            if url != URL_BOE:
                audit.opened(url, {"texto": text})
        self.assertIn(URL_BOE, audit.pending())
        with self.assertRaises(ValueError):
            audit.record("PALANTE", REASON)
        audit.opened(URL_BOE, {"texto": "La frase supuestamente literal no aparece en esta página."})
        self.assertIn(URL_BOE, audit.pending())
        with self.assertRaises(ValueError):
            audit.record("PALANTE", REASON)
        self.assertFalse(audit.decision.exists())

    def test_proof_selects_the_correct_read_despite_reordered_files(self):
        audit = Audit(self.case, 1)
        irrelevant = audit.opened(URL_BOE, {"texto": "Versión anterior"})
        ids = {audit.opened(url, {"texto": text})["id"] for url, text in SAMPLES.items()}
        ids.add(audit.record("PALANTE", REASON)["id"])
        # Un traslado por SSH cambia las fechas de modificación de los archivos.
        old = audit.root / (irrelevant["id"] + ".json")
        os.utime(old, (2_000_000_000, 2_000_000_000))
        self.assertEqual(audit.verify(ids)["dictamen"], "PALANTE")
        self.assertNotEqual(audit.proofs()[URL_BOE]["id"], irrelevant["id"])

    def test_no_reply_after_veto_or_request_for_changes(self):
        for number, decision in enumerate(("VETO", "CAMBIOS"), 1):
            audit = Audit(self.case, number)
            receipt = audit.record(decision, REASON)["id"]
            self.assertEqual(audit.verify({receipt})["dictamen"], decision)
            with self.assertRaises(Pause):
                complete(self.case, audit, {receipt}, {})
            with self.assertRaises(ValueError):
                audit.record("PALANTE", REASON)
        self.assertFalse((self.case / "resultado.json").exists())

    def test_audit_receipts_and_text_are_required(self):
        audit, ids = approve(self.case)
        proof = audit.proofs()[URL_BOE]
        with self.assertRaises(Pause):
            audit.verify(ids - {proof["id"]})
        with self.assertRaises(Pause):
            audit.verify(ids - {read_json(audit.decision)["id"]})
        (audit.root / (proof["id"] + ".txt")).write_text("Texto cambiado.")
        with self.assertRaises(Pause):
            audit.verify(ids)

    def test_changed_draft_does_not_inherit_approval(self):
        audit, ids = approve(self.case)
        with (self.case / "publicacion.md").open("a") as out:
            out.write("\nTexto añadido después de la auditoría.")
        with self.assertRaises(Pause):
            complete(self.case, audit, ids, {})
        with self.assertRaises(Pause):
            Audit(self.case, 1).verify(ids)

    def test_remote_requires_real_json_and_preserves_a_bad_delivery(self):
        audit, ids = approve(self.case)
        complete(self.case, audit, ids, {})
        self.assertTrue(validate_delivery(self.attempt, self.payload)["compartible"])
        path = self.case / "resultado.json"
        received = read_json(path)
        received["titular"] = "Una versión diferente"
        write_json(path, received)
        with self.assertRaises(Pause):
            validate_delivery(self.attempt, self.payload)
        self.assertEqual(read_json(path), received)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            validate_delivery(self.attempt, self.payload)
        self.assertFalse(path.exists())

    def test_incomplete_execution_or_mismatched_message(self):
        audit, ids = approve(self.case)
        complete(self.case, audit, ids, {})
        with self.assertRaises(ValueError):
            validate_delivery(self.attempt, {**self.payload, "text": "Otro mensaje"})
        entries = [json.loads(line) for line in read(self.attempt, "actividad.jsonl").splitlines()]
        entries[-1]["terminado"] = False
        (self.attempt / "actividad.jsonl").write_text("".join(json.dumps(row) + "\n" for row in entries))
        with self.assertRaises(ValueError):
            validate_delivery(self.attempt, self.payload)

    def article_with_thumbnails(self):
        self.payload["url"] = "https://example.org/noticia"
        write_json(self.attempt / "entrada.json", self.payload)
        capture = self.case / "captura.json"
        media = [
            {"tipo": "Imagen", "id": f"M{i}", "verificar_imagen": False, "sha256": str(i) * 64} for i in (1, 2)
        ]
        write_json(capture, {**read_json(capture), "entrada": self.payload["url"], "media": media})

    def test_article_thumbnails_allow_research_and_audited_delivery(self):
        self.article_with_thumbnails()
        verify_research(self.case, {"captura", "verificador", "origen"})
        audit, ids = approve(self.case)
        complete(self.case, audit, ids, {})
        self.assertTrue(validate_delivery(self.attempt, self.payload)["compartible"])

    def test_article_thumbnails_allow_continuation_after_changes_requested(self):
        self.article_with_thumbnails()
        decide(self.case, "CAMBIOS", "completo")
        seed = plan(self.attempt, self.payload, "revision")
        self.assertIsNotNone(seed)
        self.assertEqual(set(seed["roles"]), {"captura", "verificador", "origen"})

    def test_thumbnail_does_not_exempt_other_media_or_legacy_images(self):
        thumbnail = {"tipo": "Imagen", "verificar_imagen": False}
        for item in (
            {"tipo": "Imagen", "verificar_imagen": True},
            {"tipo": "Imagen"},
            {"tipo": "Imagen", "verificar_imagen": None},
            {"tipo": "Imagen", "verificar_imagen": 0},
            {"tipo": "Vídeo", "verificar_imagen": False},
            {"tipo": "Audio"},
        ):
            with self.subTest(item=item):
                self.assertIn("multimedia", required_roles({"media": [thumbnail, item]}))

    def test_require_origin_and_multimedia_roles_and_documents(self):
        with self.assertRaises(Pause):
            verify_research(self.case, {"captura", "verificador"})
        capture = self.case / "captura.json"
        write_json(capture, {**read_json(capture), "media": [{"tipo": "Vídeo", "id": "M1"}]})
        with self.assertRaises(Pause):
            verify_research(self.case, {"captura", "verificador", "origen", "multimedia"})

    def test_missing_result_blocks_display_and_sharing(self):
        store = new_store(self.root)
        key, case = finished(store)
        job = store.get(key)
        self.assertTrue(verified(store, job, 1)["respuesta"])
        (case / "resultado.json").unlink()
        with self.assertRaises(Conflict):
            verified(store, job, 1)
        self.assertEqual(store.shares(), [])
