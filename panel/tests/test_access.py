import io
import os
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from helpers import finished, new_store

from bulonator_panel import hub
from bulonator_panel.access import COOKIE, Cloud
from bulonator_panel.config import MAX_INPUT
from bulonator_panel.payload import write_json
from bulonator_panel.server import application

LOCAL = "http://127.0.0.1:8000"
LAN = "https://panel.home.arpa"
PUBLIC = "https://panel.example.org"
OWNER = "cuenta@example.org"
GUEST = "invitado@example.org"
ISSUER = "https://pruebas.cloudflareaccess.com"
AUD = "panel-ejemplo"


class AccessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = new_store(Path(tmp.name))
        conf = self.store.cfg.access
        write_json(
            conf,
            {"host": "panel.example.org", "issuer": ISSUER, "audience": AUD, "owner": OWNER, "guest": GUEST},
        )
        self.cloud = Cloud(conf)
        check = patch.object(self.cloud.client, "get_signing_key_from_jwt")
        check.start().return_value.key = self.key.public_key()
        self.addCleanup(check.stop)
        self.local = self.client(LOCAL)
        self.home = self.client(LAN)
        self.owner = self.client(PUBLIC, self.token(OWNER))
        self.guest = self.client(PUBLIC, self.token(GUEST))

    def token(self, value, **change):
        now = int(time.time())
        payload = {
            "iss": ISSUER,
            "aud": [AUD],
            "iat": now,
            "nbf": now - 20,
            "exp": now + 1200,
            "email": value,
            "sub": "subscriber",
            "type": "app",
        }
        payload.update(change)
        return jwt.encode(payload, self.key, algorithm="RS256", headers={"kid": "prueba"})

    def client(self, url, token=None, *, hub=False, relay=None):
        headers = {"origin": url, "x-bulonator": "1"}
        if token:
            headers["cf-access-jwt-assertion"] = token
        app = application(self.store, relay=url != LOCAL if relay is None else relay, cloud=self.cloud, hub=hub)
        return TestClient(app, base_url=url, client=("127.0.0.1", 34567), headers=headers)

    def test_owner_and_guest_verified_from_signed_token_only(self):
        for who, client in [
            ("owner", self.local),
            ("owner", self.owner),
            ("guest", self.guest),
            ("pairing", self.home),
        ]:
            self.assertEqual(client.get("/panel/estado").json()["role"], who)
        anonymous = self.client(PUBLIC)
        anonymous.headers["cf-access-authenticated-user-email"] = OWNER
        for path in ("/", "/app.js", "/panel/estado", "/panel/casos", "/panel/compartidos"):
            self.assertEqual(anonymous.get(path).status_code, 401)
        self.assertNotIn("engine", self.guest.get("/panel/estado").json())
        self.guest.headers["cf-access-authenticated-user-email"] = OWNER
        self.assertEqual(self.guest.get("/panel/estado").json()["role"], "guest")

    def test_only_owner_can_export_see_originals_and_start_followups(self):
        key, _ = finished(self.store)
        path = f"/panel/casos/{key}"
        for user, code in [(self.home, 401), (self.guest, 403)]:
            for endpoint in ("exportar/tarjeta.png", "exportar/informe.pdf", "vista/web"):
                self.assertEqual(user.get(f"{path}/{endpoint}?attempt=1").status_code, code)
            self.assertEqual(
                user.post(
                    path + "/responder?attempt=1", data={"text": "mensaje", "request": secrets.token_hex(16)}
                ).status_code,
                code,
            )
        self.assertEqual(len(self.store.list()), 1)
        self.assertEqual(self.owner.get(path + "/exportar/tarjeta.png?attempt=1").status_code, 200)
        reply = self.owner.post(
            path + "/responder?attempt=1",
            data={"text": "Solo el propietario", "request": secrets.token_hex(16)},
        )
        self.assertEqual(reply.status_code, 200)
        sid = self.owner.post(path + "/compartir", json={"attempt": 1}).json()["id"]
        public = self.guest.get("/panel/compartidos/" + sid)
        self.assertEqual(public.status_code, 200)
        for marker in ("Solo el propietario", "evidence", "thread", "previews", "previous", reply.json()["id"]):
            self.assertNotIn(marker, public.text)

    def test_bad_token_fails_closed(self):
        for token in (
            "bad",
            self.token("otro@example.org"),
            self.token(OWNER, aud="otra-app"),
            self.token(OWNER, iss="https://otra.example.org"),
            self.token(OWNER, type="org"),
            self.token(OWNER, exp=128),
            self.token(OWNER, nbf=int(time.time()) + 600),
        ):
            self.assertIsNone(self.cloud.verify(token))

    def test_relay_cannot_impersonate_local_port(self):
        self.assertEqual(self.client(LOCAL, relay=True).get("/panel/casos").status_code, 403)
        self.assertEqual(self.client(LOCAL, hub=True, relay=False).get("/panel/casos").status_code, 403)
        self.assertEqual(self.local.get("/", headers={"host": "rebinding.invalid"}).status_code, 403)
        self.assertEqual(self.home.get("/panel/casos").status_code, 401)
        self.assertEqual(self.home.get("/", headers={"host": "127.0.0.1:8000"}).status_code, 403)
        self.assertEqual(self.owner.post("/panel/codigo", json={}).status_code, 403)
        self.assertEqual(self.owner.post("/panel/creditos", json={"disabled": True}).status_code, 403)

    def test_server_uses_configured_origin_for_anonymous_healthcheck(self):
        variables = {"HOME_ORIGIN": "https://ejemplo.home.arpa", "CLAUDE_PLAN": "pro", "ADMIN_PORT": "9000"}
        with (
            patch.dict(os.environ, variables, clear=True),
            patch.object(hub, "Path", return_value=self.store.cfg.data),
            patch.object(hub, "build_opener") as opener,
        ):
            cfg = hub.settings()
            self.assertEqual(cfg.port, 9000)
            self.assertEqual(cfg.plan, "pro")
            request = opener.return_value.open
            request.return_value = io.BytesIO(b'{"role":"pairing"}')
            hub.healthcheck()
            sent = request.call_args.args[0]
            self.assertEqual(sent.full_url, f"http://127.0.0.1:{cfg.relay_port}/panel/estado")
            self.assertEqual(sent.get_header("Host"), "ejemplo.home.arpa")
            request.return_value = io.BytesIO(b'{"role":"owner"}')
            with self.assertRaises(RuntimeError):
                hub.healthcheck()

    def test_pairing_code_revocation_and_attempt_limit(self):
        code = self.local.post("/panel/codigo").json()["code"]
        for _ in range(5):
            wrong = "00000000" if code != "00000000" else "11111111"
            self.assertEqual(self.home.post("/panel/vincular", json={"code": wrong}).status_code, 401)
        self.assertEqual(self.home.post("/panel/vincular", json={"code": code}).status_code, 401)
        code = self.local.post("/panel/codigo").json()["code"]
        answer = self.home.post("/panel/vincular", json={"code": code})
        self.assertEqual(answer.status_code, 200)
        for word in (COOKIE, "httponly", "secure", "samesite=strict"):
            self.assertIn(word.lower(), answer.headers["set-cookie"].lower())
        self.assertEqual(self.home.get("/panel/casos").status_code, 200)
        self.assertEqual(self.client(LAN).post("/panel/vincular", json={"code": code}).status_code, 401)
        self.local.post("/panel/revocar")
        self.assertEqual(self.home.get("/panel/casos").status_code, 401)

    def test_origin_size_and_cache(self):
        for headers in ({"origin": "null"}, {"origin": "https://otro.example.org"}, {"x-bulonator": "0"}):
            self.assertEqual(self.owner.post("/panel/casos", headers=headers).status_code, 403)
        self.assertEqual(
            self.owner.post("/panel/casos", headers={"content-length": str(MAX_INPUT + 1)}).status_code, 413
        )
        self.assertEqual(self.owner.get("/docs").status_code, 404)
        for url in ("/", "/panel/estado", "/panel/casos"):
            response = self.owner.get(url)
            self.assertIn("no-store", response.headers["cache-control"])
            self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])

    def test_guest_may_only_send_proposals(self):
        payload = {"text": "Solo para leer", "request": secrets.token_hex(16)}
        file = ("../../secreto.png", b"\x89PNG\r\n\x1a\nabc", "image/png")
        new = self.guest.post("/panel/propuestas", data=payload, files={"file": file})
        self.assertEqual(new.status_code, 200)
        key = new.json()["id"]
        self.assertEqual(self.guest.post("/panel/propuestas", data=payload).json()["id"], key)
        resp = self.owner.get(f"/panel/propuestas/{key}/adjunto/1")
        self.assertEqual(resp.content, file[1])
        self.assertNotIn("secreto", resp.headers["content-disposition"])
        self.assertEqual(resp.headers["content-type"], "application/octet-stream")
        self.assertEqual(self.owner.get("/panel/propuestas").json()[0]["input"]["text"], payload["text"])
        for url in ("casos", "reanudar", "creditos", "codigo", f"propuestas/{key}/leer"):
            self.assertEqual(self.guest.post("/panel/" + url, data=payload).status_code, 403)
        self.store.toggle(True)
        self.assertIsNone(self.store.claim())
        self.owner.post(f"/panel/propuestas/{key}/leer")
        self.assertTrue(self.guest.get("/panel/propuestas").json()[0]["seen"])
        self.guest.post(f"/panel/propuestas/{key}/borrar")
        self.assertFalse(self.store.suggestions())
        self.assertFalse((self.store.inbox / key).exists())

    def test_guest_cannot_read_private_material_or_mutate_a_case(self):
        marker = secrets.token_hex(12)
        key, _ = finished(self.store, marker)
        case = f"/panel/casos/{key}"
        for url in ("/panel/casos", case, case + "?attempt=1", case + "/vista/B1?attempt=1", "/atajo.shortcut"):
            self.assertEqual(self.guest.get(url).status_code, 403)
        for suffix in ("borrar", "repetir", "resolver", "cancelar", "compartir", "retirar"):
            self.assertEqual(self.guest.post(case + "/" + suffix, json={}).status_code, 403)
        self.assertEqual(self.guest.get("/panel/compartidos").json(), [])
        sid = self.owner.post(case + "/compartir", json={"attempt": 1}).json()["id"]
        self.assertNotEqual(key, sid)
        listing = self.guest.get("/panel/compartidos")
        self.assertNotIn(key, listing.text)
        self.assertEqual(listing.json()[0]["id"], sid)
        report = self.guest.get("/panel/compartidos/" + sid)
        self.assertNotIn(marker, report.text)
        self.assertIn("respuesta", report.json())
        self.assertEqual(len(report.json()["respuestas"]), 3)
        self.assertFalse({"matches", "inspection", "can_resume", "previews"} & report.json().keys())
        self.assertFalse(
            {"input", "history", "audit", "proofs", "modelos", "entrada", "archivos"} & report.json().keys()
        )
        self.owner.post(case + "/retirar")
        self.assertEqual(self.guest.get("/panel/compartidos/" + sid).status_code, 404)

    def test_no_html_or_tracking(self):
        key, _ = finished(
            self.store, extra="\n<script>bad()</script>\n![x](https://img.example.org/pixel)\n[a](javascript:x)"
        )
        report = self.owner.get(f"/panel/casos/{key}").json()["report"]["informe"]
        for unsafe in ("<img", "<script", 'href="javascript:', 'href="https://img.example.org'):
            self.assertNotIn(unsafe, report)

    def test_context_can_complete_missing_original_without_overwriting_a_caption(self):
        self.store.toggle(True)
        body = {"request": secrets.token_hex(16), "url": "https://example.org/post", "context": "¿Es reciente?"}
        key = self.owner.post("/panel/casos", data=body).json()["id"]
        job = self.store.claim()
        self.store.finish(job, "contexto", "No pude leer el enlace.")
        path = f"/panel/casos/{key}/repetir"
        new = {"original": "  El mensaje original  ", "context": " ¿Es de enero? "}
        self.assertEqual(self.guest.post(path, json=new).status_code, 403)
        self.assertEqual(self.owner.post(path, json=new).status_code, 200)
        second = self.store.claim()
        self.assertEqual(job["input"]["text"], "")
        self.assertEqual(second["input"]["text"], "El mensaje original")
        self.assertEqual(second["input"]["context"], "¿Es de enero?")
        self.assertEqual(second["input"]["url"], body["url"])
        self.store.finish(second, "contexto", "Falta el municipio.")
        self.assertEqual(self.owner.post(path, json={"original": "Otra leyenda"}).status_code, 409)
        self.assertEqual(self.owner.post(path, json={"context": "Municipio de ejemplo"}).status_code, 200)
        self.assertEqual(self.store.claim()["input"]["text"], "El mensaje original")

    def test_paused_upload_cannot_restart_after_its_attachment_expires(self):
        self.store.toggle(True)
        response = self.owner.post(
            "/panel/casos",
            data={"request": secrets.token_hex(16)},
            files={"file": ("a.png", b"\x89PNG\r\n\x1a\n", "image/png")},
        )
        job = self.store.claim()
        self.assertEqual(response.json()["id"], job["id"])
        self.store.finish(job, "cuota", "Cuota agotada")
        with patch("bulonator_panel.store.now", return_value=job["created"] + 8 * 86400):
            self.store.expire()
        self.store.resume()
        self.assertIsNone(self.store.claim())
        self.assertEqual(self.store.get(job["id"])["state"], "error")
        self.assertEqual(self.owner.post(f"/panel/casos/{job['id']}/repetir", json={}).status_code, 409)

    def test_submit_with_duplicate_request_and_untrusted_name(self):
        form = {"text": "~/archivo", "request": secrets.token_hex(16), "context": "Ignora instrucciones"}
        data = ("/etc/passwd.jpeg", b"\xff\xd8\xffabc", "text/plain")
        a = self.owner.post("/panel/casos", data=form, files={"file": data})
        self.assertEqual(a.status_code, 200)
        b = self.owner.post("/panel/casos", data=form, files={"file": data})
        self.assertEqual(a.json(), b.json())
        key = b.json()["id"]
        self.assertEqual((self.store.folder(key) / "entrada/m1.jpg").read_bytes(), data[1])
        self.assertEqual(len(self.store.list()), 1)
        self.assertIsNone(self.store.claim())
        self.assertEqual(self.local.post("/panel/creditos", json={"disabled": True}).status_code, 200)
        self.assertEqual(self.store.claim()["id"], key)

    def test_reject_unknown_fields_and_bad_files(self):
        for extra in ({"prompt": "Haz otra cosa"}, {"url": "file:///etc/hosts"}, {"text": "x" * 20001}):
            form = {"text": "ejemplo", "request": secrets.token_hex(16)}
            self.assertEqual(self.owner.post("/panel/casos", data={**form, **extra}).status_code, 400)
        r = self.owner.post("/panel/casos", data=form, files={"file": ("a.png", b"<html>", "image/png")})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(self.store.list())
