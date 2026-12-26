"""Salida a Internet de los procesos de captura. El servidor web no descarga URL."""

from __future__ import annotations

import contextlib
import ipaddress
import os
import socket
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from bulonator import nucleo
from bulonator.nucleo.red import http_get
from bulonator.nucleo.util import HttpError


def public_ip(value: str) -> bool:
    try:
        addr = ipaddress.ip_address(value.split("%")[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        elif addr.sixtofour or addr.teredo or addr in ipaddress.ip_network("64:ff9b::/96"):
            return False
    return addr.is_global and not (addr.is_multicast or addr.is_reserved or addr.is_loopback)


def check_url(url: str, *, resolve=False) -> str:
    """Solo HTTP(S) público. DNS y dirección de conexión se comprueban en el proceso hijo."""
    if len(url) > 4096 or "\\" in url or any(c.isspace() or ord(c) < 32 for c in url):
        raise ValueError("Enlace no válido.")
    p = urlsplit(url)
    name = (p.hostname or "").rstrip(".").lower()
    if (
        p.scheme not in ("http", "https")
        or not name
        or p.username is not None
        or p.port not in (None, 80, 443)
        or "%" in name
        or name == "home.arpa"
        or name.endswith((".local", ".lan", ".internal", ".localhost", ".home.arpa"))
    ):
        raise ValueError("Solo se admiten enlaces web públicos sin credenciales.")
    try:
        ipaddress.ip_address(name)
    except ValueError:
        if "." not in name or name.replace(".", "").isnumeric():
            raise ValueError("El dominio debe ser público.") from None
    else:
        if not public_ip(name):
            raise ValueError("El destino no es público.")
    if resolve:
        try:
            addresses = socket.getaddrinfo(name, p.port or 443, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError) as exc:
            raise ValueError("No se pudo resolver el dominio.") from exc
        if not addresses or any(not public_ip(item[4][0]) for item in addresses):
            raise ValueError("El destino no es público.")
    return url


def guard_connections():
    """Segunda comprobación en la conexión real tras resolver o redirigir. Solo en hijos dedicados."""
    os.environ["NO_PROXY"] = "*"
    os.environ.pop("BULONATOR_PERMITIR_RED_PRIVADA", None)
    nucleo.permitir_red_privada(False)

    def audit(event, args):
        if event != "socket.connect":
            return
        sock, dest = args
        if sock.family in (socket.AF_INET, socket.AF_INET6) and (
            dest[1] not in (80, 443) or not public_ip(dest[0])
        ):
            raise PermissionError("Conexión a destino no autorizado.")

    sys.addaudithook(audit)


def browser_text(url: str, browsers: Path, *, screenshot: Path | None = None) -> tuple[str, str, str]:
    """Chromium sin perfil. Cada recurso HTTP se adquiere en Python bajo el filtro de red."""
    from playwright.sync_api import TimeoutError as BrowserTimeout
    from playwright.sync_api import sync_playwright

    check_url(url, resolve=True)
    if not browsers.is_dir():
        raise ValueError("Chromium no está instalado.")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers)
    deadline = time.monotonic() + 24
    count, total = 0, 0
    resources = {"document", "script", "xhr", "fetch", "stylesheet"}
    if screenshot:
        resources.add("image")

    def serve(route):
        nonlocal count, total
        req = route.request
        count += 1
        if (
            req.method != "GET"
            or req.resource_type not in resources
            or count > 60
            or total > 15_000_000
            or time.monotonic() > deadline
        ):
            route.abort()
            return
        try:
            check_url(req.url, resolve=True)
            status, final, headers, body = http_get(req.url, timeout=5, max_bytes=4_000_000)
            check_url(final, resolve=True)
            total += len(body)
            if (
                final != req.url
                and req.resource_type == "document"
                and urlsplit(final).hostname != urlsplit(req.url).hostname
            ):
                route.fulfill(status=302, headers={"location": final})
                return
            route.fulfill(
                status=status,
                headers={
                    k: v
                    for k, v in headers.items()
                    if k in {"content-type", "access-control-allow-origin", "content-security-policy"}
                },
                body=body,
            )
        except (HttpError, OSError, ValueError):
            route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            chromium_sandbox=True,
            proxy={"server": "http://127.0.0.1:1", "bypass": "<-loopback>"},
            args=[
                "--disable-background-networking",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--disable-quic",
            ],
        )
        try:
            ctx = browser.new_context(accept_downloads=False, service_workers="block", locale="es-ES")
            ctx.route("**/*", serve)
            ctx.route_web_socket("**/*", lambda ws: ws.close())
            page = ctx.new_page()
            page.set_default_timeout(12000)
            response = page.goto(url, wait_until="domcontentloaded", timeout=25000)
            with contextlib.suppress(BrowserTimeout):
                page.wait_for_load_state("networkidle", timeout=4000)
            final = check_url(page.url, resolve=True)
            content = page.locator("body").inner_text()[:250000].strip()
            title = page.title()
            if (
                screenshot
                and response
                and response.ok
                and content
                and "html" in response.headers.get("content-type", "")
            ):
                with contextlib.suppress(BrowserTimeout, OSError):
                    image = page.screenshot(type="jpeg", quality=78, animations="disabled", timeout=4000)
                    if len(image) <= 1024 * 1024:
                        screenshot.write_bytes(image)
        finally:
            browser.close()
    if not content:
        raise ValueError("La página no ofreció contenido legible.")
    return content, final, title


def read_source(case: Path, url: str, browsers: Path, dynamic=False) -> dict:
    check_url(url, resolve=True)
    if not dynamic:
        data = nucleo.leer(url, case, max_texto=0)
        if not data.get("texto"):
            raise ValueError("La página no ofreció texto comprobable.")
        return data
    text, final, title = browser_text(url, browsers)
    nucleo.RegistroPaginas(case).registrar(
        url, text, "leer", titulo=title, url_final=final, extra={"metodo": "Chromium"}
    )
    return {"url": url, "url_final": final, "titulo": title, "texto": text, "origen": "Chromium"}
