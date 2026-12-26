"""Autenticación del origen. El salto SSH entra en otro puerto y nunca hereda el rol del Mac."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import Path

import jwt
from starlette.requests import Request
from starlette.responses import JSONResponse

from .config import MAX_INPUT, Settings
from .store import Store

COOKIE = "__Host-bulonator"
OPEN = (
    "/",
    "/app.js",
    "/ui.js",
    "/reports.js",
    "/followup.js",
    "/compose.js",
    "/app.css",
    "/icon.svg",
    "/icon.png",
    "/manifest.webmanifest",
)
SECURITY = {
    "Cache-Control": "private, no-store, max-age=0",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; img-src 'self' blob: data:; manifest-src 'self'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'; object-src 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-Robots-Tag": "noindex, nofollow",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Resource-Policy": "same-origin",
}


@dataclass(frozen=True)
class Identity:
    role: str
    via: str


class Cloud:
    def __init__(self, path: Path):
        info = json.loads(path.read_text(encoding="utf-8"))
        self.issuer = info["issuer"]
        self.audience = info["audience"]
        self.hostname = info["host"]
        self.people = {info["owner"].strip().casefold(): "owner", info["guest"].strip().casefold(): "guest"}
        if (
            not re.fullmatch(r"https://[a-z0-9-]+\.cloudflareaccess\.com", self.issuer)
            or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]+", self.hostname)
            or len(self.people) != 2
            or not self.audience
            or not all("@" in s for s in self.people)
        ):
            raise ValueError("Configuración de Cloudflare Access incompleta.")
        self.client = jwt.PyJWKClient(self.issuer + "/cdn-cgi/access/certs", timeout=6, lifespan=300)

    def verify(self, token: str):
        if not token or len(token) > 16000:
            return None
        try:
            head = jwt.get_unverified_header(token)
            if head.get("alg") != "RS256" or not head.get("kid"):
                return None
            key = self.client.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.audience,
                options={"require": ["exp", "iss", "aud", "iat", "email", "sub"]},
                leeway=5,
            )
            if claims.get("type") != "app" or not isinstance(claims["email"], str):
                return None
            return self.people.get(claims["email"].casefold())
        except (jwt.PyJWTError, OSError, TypeError, ValueError):
            return None


def deny(message="Acceso denegado.", status=403):
    return JSONResponse({"error": message}, status_code=status, headers=SECURITY)


class Gate:
    def __init__(self, settings: Settings, store: Store, cloud: Cloud | None, relay: bool, hub: bool):
        self.cfg, self.store, self.cloud, self.relay = settings, store, cloud, relay
        self.hub = hub

    async def __call__(self, req: Request, call_next):
        host = req.headers.get("host", "")
        if len(req.headers.getlist("host")) != 1:
            return deny()
        if self.hub and not self.relay:
            # Puerto del propietario en Docker exclusivamente por socket Unix con permisos 0600.
            if req.client is not None:
                return deny()
        elif not self.hub and (not req.client or req.client.host not in ("127.0.0.1", "::1")):
            return deny()
        if not self.relay and host in self.cfg.hosts:
            origin = "http://" + host
            identity = Identity("owner", "mac")
        elif self.relay and host and self.cfg.public_host == host:
            origin = self.cfg.origin
            role = "owner" if self.store.paired(req.cookies.get(COOKIE, "")) else "pairing"
            identity = Identity(role, "home")
        elif self.relay and self.cloud and host == self.cloud.hostname:
            origin = "https://" + host
            tokens = req.headers.getlist("cf-access-jwt-assertion")
            role = await asyncio.to_thread(self.cloud.verify, tokens[0]) if len(tokens) == 1 else None
            if not role:
                return deny("Identifícate con Cloudflare Access.", 401)
            identity = Identity(role, "cloud")
        else:
            return deny()
        path = req.url.path
        if req.method not in ("GET", "HEAD", "POST"):
            return deny("Método no admitido.", 405)
        if req.method == "POST":
            if req.headers.getlist("origin") != [origin] or req.headers.get("x-bulonator") != "1":
                return deny("Abre el panel desde su dirección habitual y vuelve a intentarlo.")
            try:
                size = int(req.headers.get("content-length", "-1"))
            except ValueError:
                return deny("Tamaño no válido.", 400)
            if size < 0 or "transfer-encoding" in req.headers:
                return deny("Falta el tamaño de la petición.", 411)
            limit = 32000
            if path in ("/panel/casos", "/panel/propuestas") or re.fullmatch(
                r"/panel/casos/[a-f0-9]{32}/responder", path
            ):
                limit = MAX_INPUT
            elif re.fullmatch(r"/panel/casos/[a-f0-9]{32}/repetir", path):
                limit = 128 * 1024
            if size > limit:
                return deny("El envío es demasiado grande.", 413)
        if path not in OPEN and path != "/panel/estado":
            if identity.role == "pairing" and path != "/panel/vincular":
                return deny("Vincula el dispositivo desde el Mac.", 401)
            if identity.role == "guest" and not path.startswith(("/panel/compartidos", "/panel/propuestas")):
                return deny()
        req.state.identity = identity
        response = await call_next(req)
        response.headers.update(SECURITY)
        return response
