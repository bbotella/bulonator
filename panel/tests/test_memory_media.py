"""Coincidencias y contraste multimedia sin red ni modelos remotos."""

import hashlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import REASON, SAMPLES, draft, finished, new_store, submit
from PIL import Image, ImageDraw

from bulonator_panel import bridge, engine, intake, visual, worker
from bulonator_panel.config import DAY, Pause
from bulonator_panel.editorial import Audit, check_draft, complete, read
from bulonator_panel.inspection import category, check_comparisons, missing_images
from bulonator_panel.payload import read_json, write_json
from bulonator_panel.recall import address, match, query, related, similar_image, similar_text, tokens
from bulonator_panel.views import detail, preview
from bulonator_panel.wire import archive


def poster(path, scale=1, quality=90):
    img = Image.new("RGB", (640, 360), "#eee")
    draw = ImageDraw.Draw(img)
    draw.polygon([(34, 40), (538, 280), (90, 259)], fill="black")
    draw.ellipse([310, 20, 590, 219], fill="#3956bc")
    draw.rectangle((380, 75, 469, 154), fill="white")
    img.resize((round(img.width * scale), round(img.height * scale))).save(path, quality=quality)


class CaseTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = new_store(self.root)
        self.store.toggle(True)

    async def test_private_lookup_halts_before_claude_then_user_can_verify_anyway(self):
        msg = "Las bibliotecas municipales del casco antiguo abren mañana toda la noche"
        previous, _ = finished(self.store, text=msg)
        key = submit(self.store, msg)
        job = self.store.claim()

        async def local(cfg, attempt):
            intake.prepare(attempt, self.root / "no-voice", self.root / "no-browser")

        with (
            patch.object(engine, "session", return_value="prueba"),
            patch.object(engine, "prepare", side_effect=local),
            patch.object(engine, "invoke") as launch,
        ):
            await worker.process(self.store, job)
            launch.assert_not_awaited()
        result = detail(self.store, key, None)
        self.assertEqual(result["state"], "coincidencia")
        self.assertEqual(result["matches"][0]["id"], previous)
        self.assertIsNone(result["report"])
        self.assertIsNone(result["verdict"])
        self.store.retry(key)
        next_job = self.store.claim()
        with (
            patch.object(engine, "session", return_value="prueba"),
            patch.object(engine, "prepare", side_effect=local),
            patch.object(engine, "invoke", side_effect=Pause("cuota", "Simulación")) as launch,
        ):
            await worker.process(self.store, next_job)
            launch.assert_awaited_once()
        self.assertEqual(self.store.get(previous)["state"], "listo")

    def test_text_pictures_and_tracking_are_candidates_not_verdicts(self):
        self.assertEqual(
            address("https://example.org/hilo?utm_source=avisos&id=3&fbclid=1"), "https://example.org/hilo?id=3"
        )
        self.assertNotEqual(address("https://example.org/?id=4"), address("https://example.org/?id=3"))
        self.assertTrue(
            similar_text(
                [tokens("Abren bibliotecas municipales toda la noche en Málaga capital")],
                [tokens("Málaga capital abre las bibliotecas municipales toda la noche")],
            )
        )
        self.assertFalse(similar_text([tokens("Reenviado muchas veces")], [tokens("Reenviado muchas veces")]))
        p1, p2, empty = [self.root / x for x in ("uno.jpg", "dos.jpg", "nada.jpg")]
        poster(p1)
        poster(p2, 0.65, 70)
        x, y = visual.appearance(p1), visual.appearance(p2)
        self.assertTrue(similar_image([x], [y]))
        Image.new("RGB", (44, 48), "white").save(empty)
        self.assertIsNone(visual.appearance(empty))
        cap = {
            "media": [],
            "mensaje": "Mensaje diferente",
            "contexto": "",
            "entrada": "https://example.org/primera",
        }
        case = self.root / "caso"
        (case / "media").mkdir(parents=True)
        write_json(case / "captura.json", cap)
        write_json(case / "media/memoria.json", {"visual": [x]})
        first = query(case)
        write_json(
            case / "captura.json",
            {**cap, "mensaje": "Otro pie de foto", "entrada": "https://example.org/segunda"},
        )
        write_json(case / "media/memoria.json", {"visual": [y]})
        self.assertEqual(match(first, query(case)), "visual")
        self.assertFalse(match(first, query(case, include_media=False)))
        self.assertEqual(match({**first, "files": ["hash"]}, {**query(case), "files": ["hash"]}), "file")

    def test_an_article_thumbnail_or_generic_query_cannot_match_an_unrelated_link(self):
        case = self.root / "news"
        case.mkdir()
        cap = {
            "mensaje": "¿Puedes comprobar si esta noticia es verdad?",
            "media": [{"tipo": "Imagen", "sha256": "mismo-logo", "verificar_imagen": False}],
            "entrada": "https://example.org/cultura",
        }
        write_json(case / "captura.json", cap)
        visual.remember(case, cap["media"])
        first = query(case)
        write_json(case / "captura.json", {**cap, "entrada": "https://example.org/deportes"})
        self.assertFalse(match(first, query(case)))

    def test_missing_result_cannot_be_recommended(self):
        _, case = finished(self.store, text="Han cambiado el horario del mercado.")
        first = query(case)
        self.assertTrue(related(self.store, "new", first))
        (case / "resultado.json").unlink()
        self.assertFalse(related(self.store, "new", first))

    def test_changed_caption_age_expiry_and_tampering(self):
        key, case = finished(
            self.store, text="Reabren las bibliotecas municipales hasta la madrugada en Alicante."
        )
        first = query(case)
        self.assertEqual(related(self.store, "new", first)[0]["caution"], "same")
        self.assertEqual(
            related(self.store, "new", {**first, "context": "¿También en otra ciudad?"})[0]["caution"],
            "changed",
        )
        self.assertEqual(related(self.store, key, first), [])
        created = self.store.get(key)["created"]
        with patch("bulonator_panel.store.now", return_value=created + 9 * DAY):
            self.assertEqual(related(self.store, "new", first)[0]["caution"], "time")
        with patch("bulonator_panel.store.now", return_value=created + 31 * DAY):
            self.assertFalse(related(self.store, "new", first))
        (case / "informe.md").write_text("distinto")
        self.assertFalse(related(self.store, "new", first))

    def test_candidate_media_attribution_requires_public_evidence_and_visual_review(self):
        key = submit(self.store)
        job = self.store.claim()
        case = draft(self.store.attempt_dir(job), job["input"])
        folder = case / "media/M1"
        folder.mkdir(parents=True, exist_ok=True)
        img = folder / "imagen.jpg"
        poster(img)
        cap = read_json(case / "captura.json")
        cap["media"] = [
            {
                "tipo": "Imagen",
                "id": "M1",
                "sha256": hashlib.sha256(img.read_bytes()).hexdigest(),
                "imagenes": ["media/M1/imagen.jpg"],
                "verificar_imagen": True,
            }
        ]
        write_json(case / "captura.json", cap)
        self.assertFalse(check_draft(case)["informe_ok"])
        (case / "evidencias/multimedia-M1.md").write_text("Ficha de prueba")
        markdown = read(case, "informe.md")

        def update(value, ref=""):
            section = f"### M1: Un cartel → {value}\n\nLa leyenda no permite fechar la imagen.\n<!-- Evidencias: {ref} -->\n\n"
            (case / "informe.md").write_text(markdown.replace("## Fuentes", section + "## Fuentes"))

        for finding in (
            "generado-con-IA",
            "manipulado (recorte)",
            "descontextualizado (fecha)",
            "auténtico-en-su-contexto",
        ):
            update(finding)
            self.assertFalse(check_draft(case)["informe_ok"], finding)
        update("no-determinado")
        self.assertTrue(check_draft(case)["ok"])
        self.assertEqual(category("descontextualizado (fecha)"), "date")
        self.assertEqual(category("manipulado (recorte)"), "clip")
        self.assertEqual(category("no-determinado (indicios de IA)"), "possible_ai")
        public = self.root / "publica.jpg"
        poster(public, 0.55, 65)
        with (
            patch("bulonator_panel.visual.check_url", return_value="https://example.org/origen.jpg"),
            patch("bulonator_panel.visual.download", return_value={"archivo": str(public)}),
        ):
            pair = visual.compare(case, "M1", "https://example.org/origen.jpg", self.root)
        self.assertEqual(pair["aspecto"], "parecido visual")
        self.assertFalse(pair["misma_huella"])
        self.assertEqual(set(pair["vistas"]), {"A1", "B1"})
        self.assertEqual(set(bridge.pictures(case)), set(missing_images(case, set())))
        audit = Audit(case, 1)
        ids = {audit.opened(url, {"texto": text})["id"] for url, text in SAMPLES.items()}
        with self.assertRaisesRegex(ValueError, "ver_imagen"):
            audit.record("PALANTE", REASON)
        audit.seen.update(bridge.pictures(case))
        ids.add(audit.record("PALANTE", REASON)["id"])
        with self.assertRaises(Pause):
            audit.verify(ids, seen=set())
        result = complete(case, audit, ids, {}, seen=audit.seen)
        self.store.finish(job, "listo", report=result)
        data = detail(self.store, key, None)
        self.assertTrue(data["inspection"][0]["pair"])
        self.assertNotIn("origen.jpg", str(data["report"]))
        self.assertNotIn("pair", str(data["report"]))
        self.assertTrue(preview(self.store, key, 1, "B1").startswith(b"\xff\xd8"))
        self.assertIn("trabajo/media/vista-B1.jpg", archive(case.parent))
        (case / "media/vista-B1.jpg").write_bytes(b"modificada")
        with self.assertRaises(ValueError):
            check_comparisons(case)
        with patch("bulonator_panel.views.now", return_value=job["created"] + 8 * DAY):
            self.assertNotIn("pair", detail(self.store, key, None)["inspection"][0])
            with self.assertRaises(KeyError):
                preview(self.store, key, 1, "B1")

    def test_refuse_private_or_unrecognized_comparison(self):
        case = self.root / "caso"
        case.mkdir()
        write_json(
            case / "captura.json",
            {"media": [{"id": "M1", "tipo": "Imagen", "imagenes": ["media/M1/imagen.jpg"]}]},
        )
        with patch("bulonator_panel.visual.download") as down:
            for label, url in (("M1", "http://127.0.0.1/x.jpg"), ("../M2", "https://example.org/y.jpg")):
                with self.assertRaises(ValueError):
                    visual.compare(case, label, url, self.root)
            down.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg"), "Se necesita FFmpeg")
    def test_cut_is_timed_and_does_not_assign_a_grade(self):
        clip = self.root / "clip.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                "color=black:s=320x240:r=8:d=2",
                "-f",
                "lavfi",
                "-i",
                "color=white:s=320x240:r=8:d=2",
                "-filter_complex",
                "[0:v][1:v]concat=n=2:v=1:a=0[v]",
                "-map",
                "[v]",
                "-c:v",
                "mpeg4",
                str(clip),
            ],
            check=True,
            timeout=12,
        )
        self.assertEqual(intake._scene_changes(clip), [2.0])
