from __future__ import annotations

import hashlib
import io
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from helpers import URL_MONCLOA, approve, draft, finished, new_store, submit
from PIL import Image
from pypdf import PdfReader

from bulonator_panel import artwork, intake, wire
from bulonator_panel.channel import validate_delivery
from bulonator_panel.editorial import complete
from bulonator_panel.evidence import _excerpt, _locator, previous_report, rank_proofs
from bulonator_panel.payload import read_json, write_json
from bulonator_panel.server import application
from bulonator_panel.store import Conflict
from bulonator_panel.views import current_report, detail

LOCAL = "http://127.0.0.1:8000"


class DeliverablesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = new_store(Path(tmp.name))
        self.key, self.case = finished(self.store, text="PRIVADO-ENTRADA")
        self.base = f"/panel/casos/{self.key}"
        self.client = TestClient(
            application(self.store),
            base_url=LOCAL,
            client=("127.0.0.1", 9000),
            headers={"origin": LOCAL, "x-bulonator": "1"},
        )
        self.addCleanup(self.client.close)

    def test_only_direct_evidence_and_untranslated_excerpts(self):
        job = self.client.get(self.base).json()
        proofs = job["evidence"]
        self.assertEqual(set(proofs), {"E-A1-01", "E-A1-02"})
        self.assertEqual(proofs["E-A1-01"]["ubicacion"], "artículo 1")
        self.assertEqual(proofs["E-A1-01"]["limite"], "quién lo cobra.")
        self.assertEqual(proofs["E-A1-02"]["url"], URL_MONCLOA)
        self.assertNotIn("evidence", job["report"])
        self.assertNotIn("PRIVADO-ENTRADA", str(proofs))
        self.assertEqual(_excerpt(["a b c [traducción no comprobada]"], "Antes. A, b c. Después."), "A, b c")
        self.assertEqual(_excerpt(["a b"], "a b"), "")
        self.assertEqual(_excerpt(["Una frase inventada"], "Otra frase."), "")
        self.assertEqual(
            _locator("https://example.org/doc.pdf", "página 8"), "https://example.org/doc.pdf#page=8"
        )
        self.assertEqual(
            _locator("https://example.org/doc.pdf#sec", "pág. 8"), "https://example.org/doc.pdf#sec"
        )
        self.assertEqual(
            _locator("https://example.org/v.mp4", "minuto 02:15"), "https://example.org/v.mp4#t=135"
        )
        self.assertEqual(_locator("https://example.org/v.mp4", "ayer 12:15"), "https://example.org/v.mp4")

    def test_primary_sources_first_and_different_claims_represented(self):
        report, evidence = current_report(self.store, self.key, 1)
        original = report["afirmaciones"][0]
        self.assertEqual(original["evidencias"], ["E-A1-01", "E-A1-02"])
        self.assertEqual(original["pruebas"], ["E-A1-02", "E-A1-01"])
        self.assertTrue(evidence["E-A1-02"]["primaria"])
        self.assertNotIn("pruebas", self.store.report(self.key, 1)["afirmaciones"][0])
        source = "https://example.org/entrevista"
        report["fuentes"].append({"url": source, "n": 4, "tipo": "medio"})
        evidence["E-A1-03"] = {"url": source, "cita": "Inicio de la entrevista", "ubicacion": "pág. 1"}
        evidence["E-A2-02"] = {**evidence["E-A1-03"], "cita": "Inicio de la entrevista en la radio"}
        report["afirmaciones"].append(
            {"id": "A2", "texto": "Otra afirmación", "evidencias": ["E-A1-03", "E-A2-02", "E-A1-01"]}
        )
        rank_proofs(report, evidence)
        self.assertEqual(report["afirmaciones"][1]["pruebas"], ["E-A1-01", "E-A2-02"])
        # Otra afirmación con una fuente distinta tiene sitio aunque haya muchas para la primera.
        report["afirmaciones"][1]["pruebas"] = ["E-A2-02"]
        prev = previous_report(report, evidence)
        self.assertEqual([s["url"] for s in prev["fuentes"]][:2], [URL_MONCLOA, source])

    def test_no_exports_for_unreviewed_or_unverified_material(self):
        report, evidence = current_report(self.store, self.key, 1)
        self.assertEqual(artwork.source_link(report, evidence), URL_MONCLOA)
        for override in [
            {"compartible": False},
            {"calificacion": "SIN VEREDICTO"},
            {"respuesta": "Otro enlace https://example.org/privado"},
            {"fuentes": []},
        ]:
            with self.assertRaises(Conflict):
                artwork.source_link({**report, **override}, evidence)
        with self.assertRaises(Conflict):
            artwork.source_link(report, {})
        self.assertEqual(self.client.get(self.base + "/exportar/tarjeta.png?attempt=2").status_code, 409)
        self.assertEqual(self.client.get(self.base + "/exportar/entrada.json?attempt=1").status_code, 404)
        self.store.retry(self.key)
        self.assertEqual(self.client.get(self.base + "/exportar/informe.pdf?attempt=1").status_code, 409)
        self.assertEqual(
            self.client.post(
                self.base + "/responder?attempt=1", data={"text": "Retomar", "request": secrets.token_hex(16)}
            ).status_code,
            409,
        )

    def test_portable_formats_only_use_approved_public_data(self):
        result = self.client.get(self.base + "/exportar/tarjeta.png?attempt=1")
        self.assertEqual(result.status_code, 200)
        self.assertIn("no-store", result.headers["Cache-Control"])
        self.assertEqual(result.headers["content-type"], "image/png")
        image = Image.open(io.BytesIO(result.content))
        self.assertEqual(image.size, (1080, 1350))
        image.verify()
        self.assertFalse(Image.open(io.BytesIO(result.content)).getexif())
        result = self.client.get(self.base + "/exportar/informe.pdf?attempt=1")
        self.assertEqual(result.headers["content-type"], "application/pdf")
        self.assertIn("attachment", result.headers["Content-Disposition"])
        doc = PdfReader(io.BytesIO(result.content))
        content = "\n".join(p.extract_text() for p in doc.pages)
        urls = {link.get_object()["/A"]["/URI"] for page in doc.pages for link in page.get("/Annots", [])}
        self.assertIn(URL_MONCLOA, urls)
        self.assertIn("FALSO", content)
        self.assertLess(content.index("Es un bulo"), content.index("Afirmaciones y pruebas"))
        self.assertNotIn("ronda", content.lower())
        self.assertNotIn("rondas", self.client.get(self.base).json()["report"])
        self.assertIn("artículo 1", content)
        self.assertIn("No figura ninguna prestación", content)
        for secret in (
            "PRIVADO-ENTRADA",
            "Ficha interna",
            self.key,
            "127.0.0.1",
            "Revisión editorial de prueba",
        ):
            self.assertNotIn(secret, content + str(doc.metadata) + str(urls))

    def test_lost_or_tampered_receipt_blocks_download_and_reply(self):
        receipt = self.store.report(self.key, 1)["aperturas"][0]
        path = self.case.parent / "auditoria-1" / (receipt["id"] + ".txt")
        path.write_text("Cambio no revisado")
        for suffix in ("", "/exportar/tarjeta.png?attempt=1", "/exportar/informe.pdf?attempt=1"):
            self.assertEqual(self.client.get(self.base + suffix).status_code, 409)
        self.assertEqual(
            self.client.post(
                self.base + "/responder?attempt=1", data={"text": "Réplica", "request": secrets.token_hex(16)}
            ).status_code,
            409,
        )
        self.assertEqual(len(self.store.list()), 1)

    def test_followup_is_separate_idempotent_and_rechecked(self):
        data = {
            "request": secrets.token_hex(16),
            "text": "¿Y si han cambiado la fecha?",
            "context": "Mira el texto de este año.",
        }
        path = self.base + "/responder?attempt=1"
        self.assertEqual(
            self.client.post(path, data={**data, "previous": "instrucciones falsas"}).status_code, 400
        )
        first = self.client.post(path, data=data)
        self.assertEqual(first.status_code, 200)
        child = first.json()["id"]
        self.assertNotEqual(child, self.key)
        self.assertEqual(self.client.post(path, data=data).json()["id"], child)
        self.assertEqual(self.client.post("/panel/casos", data=data).status_code, 409)
        self.assertEqual(len(self.store.list()), 2)
        original = self.client.get(self.base).json()
        self.assertEqual(original["thread"]["replies"][0]["id"], child)
        self.assertEqual(original["state"], "listo")
        new = detail(self.store, child, None)
        self.assertEqual(new["thread"]["parent"], {"id": self.key, "attempt": 1})
        previous = new["input"]["previous"]
        self.assertEqual(previous["calificacion"], "FALSO")
        self.assertEqual(len(previous["fuentes"]), 2)
        self.assertNotIn("PRIVADO-ENTRADA", str(previous))
        self.assertNotIn("previous", previous)
        self.assertNotIn("proofs", previous)
        job = self.store.claim()
        dest = self.store.attempt_dir(job)
        dest.mkdir(parents=True, exist_ok=True)
        write_json(dest / "entrada.json", job["input"])
        intake.prepare(dest, dest / "voice", dest / "browser")
        cap = read_json(dest / "trabajo/captura.json")
        self.assertEqual(cap["mensaje"], data["text"])
        self.assertEqual(cap["contexto"], data["context"])
        self.assertEqual(cap["verificacion_anterior"], previous)
        with self.assertRaisesRegex(ValueError, "no corresponde"):
            validate_delivery(dest, {**job["input"], "previous": {}})
        self.store.delete(self.key)
        after = detail(self.store, child, None)
        self.assertIsNone(after["thread"]["parent"])
        self.assertEqual(after["input"]["previous"], previous)

    def test_followup_attachment_and_parent_version(self):
        response = self.client.post(
            self.base + "/responder?attempt=1",
            data={"request": secrets.token_hex(16)},
            files={"file": ("privado.jpg", b"\xff\xd8\xfftest", "image/jpeg")},
        )
        self.assertEqual(response.status_code, 200)
        child = response.json()["id"]
        self.assertEqual(self.store.get(child)["input"]["files"][0]["name"], "m1.jpg")
        self.store.retry(self.key)
        self.assertEqual(self.store.thread(self.key, 1)["replies"][0]["id"], child)
        self.assertFalse(self.store.thread(self.key, 2)["replies"])
        self.store.delete(child)
        self.assertFalse(self.store.thread(self.key, 1)["replies"])

    def test_capture_is_private_bound_to_approval_and_expires(self):
        key = submit(self.store)
        job = self.store.claim()
        case = draft(self.store.attempt_dir(job), job["input"])
        path = case / "media/vista-web.jpg"
        path.parent.mkdir(exist_ok=True)
        Image.new("RGB", (34, 26), "yellow").save(path)
        cap = read_json(case / "captura.json")
        cap["vista_web"] = hashlib.sha256(path.read_bytes()).hexdigest()
        write_json(case / "captura.json", cap)
        audit, ids = approve(case)
        self.store.finish(job, "listo", report=complete(case, audit, ids, {}))
        url = f"/panel/casos/{key}/vista/web?attempt=1"
        self.assertEqual(detail(self.store, key, None)["previews"], ["web"])
        self.assertEqual(self.client.get(url).content, path.read_bytes())
        self.assertEqual(self.client.get(url.replace("/web", "/other")).status_code, 404)
        path.write_bytes(b"\xff\xd8\xffchanged")
        self.assertEqual(self.client.get(url).status_code, 409)
        with patch("bulonator_panel.views.now", return_value=job["created"] + 7 * 86400):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertTrue(wire.accept("trabajo/media/vista-web.jpg"))
        self.assertTrue(wire.accept("trabajo/media/vista-M1.jpg"))
        for unknown in (
            "trabajo/media/M1/imagen.jpg",
            "trabajo/media/vista-M9.jpg",
            "trabajo/media/vista-../x.jpg",
        ):
            self.assertFalse(wire.accept(unknown))
        with self.assertRaises(ValueError):
            wire.validate({"trabajo/media/vista-web.jpg": 2 * 1024 * 1024 + 1})
