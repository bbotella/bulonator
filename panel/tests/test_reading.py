"""Un informe incompleto nunca da al lector el veredicto del borrador."""

import tempfile
import unittest
from pathlib import Path

from helpers import REASON, draft, finished, new_store, submit

from bulonator_panel.editorial import MAX_ROUNDS, Audit
from bulonator_panel.profile import COORDINATOR, FIX, PLAIN_LANGUAGE
from bulonator_panel.store import Conflict
from bulonator_panel.views import current_report, detail


class ReadingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = new_store(Path(tmp.name))
        self.store.toggle(True)

    def rejected(self, outcome, number=MAX_ROUNDS):
        key = submit(self.store)
        job = self.store.claim()
        case = draft(self.store.attempt_dir(job), job["input"])
        decision = Audit(case, number)
        decision.record(outcome, REASON)
        (case / "03-auditoria.md").write_text(f"## Ronda {number} · {outcome}\n\n{REASON}")
        self.store.finish(job, "revision", "La auditoría ha pedido más cambios.")
        return key, case

    def test_revision_and_previous_attempt(self):
        key, _ = self.rejected("CAMBIOS")
        info = detail(self.store, key, None)
        self.assertEqual(info["review_reason"], "correction")
        self.assertIsNone(info["verdict"])
        self.assertIsNone(info["report"])
        self.assertIn("Ronda", info["audit"])
        with self.assertRaises(Conflict):
            current_report(self.store, key, 1)
        self.store.retry(key)
        self.store.claim()
        self.assertEqual(detail(self.store, key, 1)["review_reason"], "correction")
        self.assertNotIn("review_reason", detail(self.store, key, None))

    def test_no_guess_from_the_markdown_or_a_stale_decision(self):
        key, case = self.rejected("VETO")
        self.assertEqual(detail(self.store, key, None)["review_reason"], "rejected")
        (case / "informe.md").write_text("Borrador modificado")
        (case / "03-auditoria.md").write_text("## Ronda 2 · PALANTE")
        info = detail(self.store, key, None)
        self.assertEqual(info["review_reason"], "")
        self.assertIsNone(info["report"])
        key, _ = self.rejected("CAMBIOS", number=1)
        self.assertEqual(detail(self.store, key, None)["review_reason"], "")

    def test_public_view_has_no_internal_decisions(self):
        key, _ = finished(self.store)
        info = detail(self.store, key, None)
        self.assertNotIn("review_reason", info)
        self.assertFalse({"rondas", "audit", "auditoria", "motivo"} & info["report"].keys())
        self.assertEqual(self.store.report(key, 1)["auditoria"]["rondas"], 1)

    def test_readability_applies_to_first_draft_and_corrections(self):
        for instructions in (COORDINATOR, FIX):
            self.assertIn(PLAIN_LANGUAGE, instructions)
