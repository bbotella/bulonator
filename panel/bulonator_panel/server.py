"""Web privada y contratos del panel. Ninguna ruta acepta órdenes, herramientas o rutas de disco."""

from __future__ import annotations

import asyncio
import re
import tempfile
import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import UploadFile

from .access import COOKIE, OPEN, Cloud, Gate, deny
from .artwork import card, source_link
from .config import APP, DAY, MAX_CONTEXT, MAX_FILE, MAX_FILES, MAX_TEXT
from .evidence import previous_report
from .payload import identify, make_input
from .printout import pdf
from .store import Conflict, Store
from .views import current_report, detail, preview, verified

WEB = APP / "web"
RENDER = threading.Lock()


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Pair(Form):
    code: str = Field(pattern=r"^[0-9]{8}$")


class Credit(Form):
    disabled: bool


class Retry(Form):
    original: str | None = Field(default=None, max_length=MAX_TEXT)
    context: str | None = Field(default=None, max_length=MAX_CONTEXT)


class Publish(Form):
    attempt: int = Field(ge=1)


async def receive(req: Request, store: Store, suggestion=False, *, parent: tuple[str, int] | None = None):
    with tempfile.TemporaryDirectory(dir=store.cfg.data, prefix=".carga-") as work:
        staging = Path(work) / "entrada"
        staging.mkdir(mode=0o700)
        files, total = [], 0
        async with req.form(max_files=MAX_FILES, max_fields=4, max_part_size=90000) as form:
            for field, part in form.multi_items():
                if field not in ("text", "context", "url", "request", "file"):
                    raise ValueError("Hay un campo desconocido.")
                if field != "file":
                    if not isinstance(part, str) or len(form.getlist(field)) != 1:
                        raise ValueError("Revisa el formulario.")
                    continue
                if not isinstance(part, UploadFile) or len(files) >= MAX_FILES:
                    raise ValueError("Adjunta como máximo cuatro archivos.")
                head = await part.read(32)
                kind, ext = identify(head)
                name = f"m{len(files) + 1}.{ext}"
                total += len(head)
                with (staging / name).open("xb") as out:
                    out.write(head)
                    while chunk := await part.read(256 * 1024):
                        total += len(chunk)
                        if total > MAX_FILE:
                            raise ValueError("El conjunto de archivos supera los 80 MB.")
                        out.write(chunk)
                    files.append({"name": name, "size": out.tell(), "kind": kind})
            request_id = form.get("request", "")
            if not re.fullmatch(r"[a-z0-9-]{24,64}", request_id):
                raise ValueError("Identificador de envío no válido.")
            payload = make_input(form.get("text", ""), form.get("url", ""), form.get("context", ""), files)
        if parent:
            report, evidence = await asyncio.to_thread(current_report, store, *parent)
            payload["previous"] = previous_report(report, evidence)
        if suggestion:
            key = await asyncio.to_thread(store.suggest, request_id, payload, staging)
        else:
            key = await asyncio.to_thread(store.submit, request_id, payload, staging, parent=parent)
        return {"id": key}


def application(store: Store, *, relay=False, cloud=None, hub=False):
    cfg = store.cfg
    if cloud is None and cfg.access.is_file():
        cloud = Cloud(cfg.access)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.middleware("http")(Gate(cfg, store, cloud, relay, hub))

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return deny("Ya no está disponible.", 404)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return deny(str(exc), 409)

    @app.exception_handler(ValueError)
    async def bad(request, exc):
        return deny(str(exc) if type(exc) is ValueError else "Datos incorrectos.", 400)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return deny("Revisa el formato y el tamaño de los datos.", 422)

    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        return deny("No se pudo completar la operación.", 500)

    @app.get("/panel/estado")
    def status(request: Request):
        identity = request.state.identity
        info = {"role": identity.role, "via": identity.via}
        if identity.role == "owner":
            info.update(
                store.status(),
                home=cfg.origin,
                guest=bool(cloud),
                cloud="https://" + cloud.hostname if cloud else "",
                plan=cfg.plan.capitalize(),
                model=cfg.model,
                online=True,
                audio=cfg.voice.is_file(),
                browser=cfg.browser.is_dir(),
                shortcut=(cfg.data / "Verificar con Bulonator.shortcut").is_file(),
            )
            if hub:
                info.update(store.presence())
        return info

    @app.post("/panel/vincular")
    def pair(request: Request, form: Pair):
        if request.state.identity.via != "home":
            return deny()
        token = store.pair(form.code)
        if not token:
            return deny("Código incorrecto, agotado o caducado. Genera uno nuevo en el Mac.", 401)
        from starlette.responses import JSONResponse

        response = JSONResponse({"ok": True})
        response.set_cookie(
            COOKIE, token, max_age=30 * DAY, path="/", httponly=True, secure=True, samesite="strict"
        )
        return response

    @app.post("/panel/codigo")
    def code(request: Request):
        if request.state.identity.via != "mac" or not cfg.origin:
            return deny()
        return {"code": store.new_code()}

    @app.post("/panel/revocar")
    def revoke(request: Request):
        if request.state.identity.via != "mac":
            return deny()
        store.revoke()
        return {"ok": True}

    @app.post("/panel/salir")
    def logout(request: Request):
        if request.state.identity.via != "home":
            return deny()
        store.revoke(request.cookies[COOKIE])
        return {"ok": True}

    @app.post("/panel/creditos")
    def credits(request: Request, form: Credit):
        if request.state.identity.via != "mac":
            return deny()
        store.toggle(form.disabled)
        if form.disabled:
            store.resume()
        return {"ok": True}

    @app.post("/panel/reanudar")
    def resume():
        store.resume()
        return {"ok": True}

    @app.get("/panel/casos")
    def index():
        return store.list()

    @app.post("/panel/casos")
    async def submit(request: Request):
        return await receive(request, store)

    @app.get("/panel/casos/{key}")
    def job(key: str, attempt: int | None = None):
        return detail(store, key, attempt)

    @app.get("/panel/casos/{key}/exportar/{name}")
    def export(key: str, attempt: int, name: str):
        if name not in ("tarjeta.png", "informe.pdf"):
            raise KeyError(name)
        # ReportLab comparte el registro de fuentes. Acotar también la memoria de renderizado.
        with RENDER:
            report, evidence = current_report(store, key, attempt)
            url = source_link(report, evidence)
            if name == "tarjeta.png":
                data, kind = card(report, url), "image/png"
            else:
                data, kind = pdf(report, evidence), "application/pdf"
        return Response(
            data,
            media_type=kind,
            headers={"Content-Disposition": f'attachment; filename="bulonator-{name}"'},
        )

    @app.get("/panel/casos/{key}/vista/{label}")
    def original(key: str, label: str, attempt: int):
        return Response(preview(store, key, attempt, label), media_type="image/jpeg")

    @app.post("/panel/casos/{key}/responder")
    async def followup(request: Request, key: str, attempt: int):
        return await receive(request, store, parent=(key, attempt))

    @app.post("/panel/casos/{key}/cancelar")
    def cancel(key: str):
        store.cancel(key)
        return {"ok": True}

    @app.post("/panel/casos/{key}/repetir")
    def retry(key: str, form: Retry):
        if any("\x00" in (field or "") for field in (form.context, form.original)):
            raise ValueError("Revisa el texto.")
        store.retry(
            key, form.context.strip() if form.context is not None else None, (form.original or "").strip()
        )
        return {"ok": True}

    @app.post("/panel/casos/{key}/borrar")
    def delete(key: str):
        store.delete(key)
        return {"ok": True}

    @app.post("/panel/casos/{key}/resolver")
    def resolve_pending(key: str, form: Publish):
        store.retry(key, resume_from=form.attempt)
        return {"ok": True}

    @app.post("/panel/casos/{key}/compartir")
    def share(key: str, form: Publish):
        if not cloud:
            return deny()
        job = store.get(key)
        if job["state"] != "listo" or job["attempt"] != form.attempt:
            raise Conflict("Solo puedes compartir el informe actual tras su auditoría.")
        public = verified(store, job, form.attempt)
        if not public or public.get("solo_informe"):
            raise Conflict("No hay informe para compartir.")
        return {"id": store.share(key, form.attempt, public)}

    @app.post("/panel/casos/{key}/retirar")
    def unshare(key: str):
        store.unshare(key)
        return {"ok": True}

    @app.get("/panel/compartidos")
    def shared_list(request: Request):
        return store.shares(request.state.identity.role == "owner")

    @app.get("/panel/compartidos/{sid}")
    def shared_case(sid: str):
        return store.shared(sid)

    @app.get("/panel/propuestas")
    def suggestions():
        return store.suggestions()

    @app.post("/panel/propuestas")
    async def suggestion(request: Request):
        if request.state.identity.role != "guest":
            return deny()
        return await receive(request, store, True)

    @app.get("/panel/propuestas/{sid}/adjunto/{number}")
    def attachment(sid: str, number: int):
        item = next((p for p in store.suggestions() if p["id"] == sid), None)
        if not item or not 1 <= number <= len(item["input"]["files"]):
            raise KeyError(sid)
        name = item["input"]["files"][number - 1]["name"]
        return FileResponse(store.inbox / sid / name, media_type="application/octet-stream", filename=name)

    @app.post("/panel/propuestas/{sid}/leer")
    def mark(request: Request, sid: str):
        if request.state.identity.role != "owner":
            return deny()
        store.mark(sid)
        return {"ok": True}

    @app.post("/panel/propuestas/{sid}/borrar")
    def remove(sid: str):
        store.mark(sid, True)
        return {"ok": True}

    @app.get("/atajo.shortcut")
    def shortcut():
        path = cfg.data / "Verificar con Bulonator.shortcut"
        if not path.is_file():
            raise KeyError("atajo")
        return FileResponse(path, filename=path.name, media_type="application/octet-stream")

    def static(path):
        name = path.removeprefix("/") or "index.html"

        def send():
            return FileResponse(WEB / name)

        return send

    for path in OPEN:
        app.add_api_route(path, static(path), methods=["GET", "HEAD"])
    return app
