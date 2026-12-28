"""Entradas tipadas. Una cadena que se parezca a una ruta sigue siendo texto."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import warnings
from pathlib import Path

from bulonator import nucleo
from bulonator.nucleo.captura import MEDIA_EXT
from bulonator.nucleo.caso import SUBCARPETAS
from bulonator.nucleo.lectura import texto_pdf
from bulonator.nucleo.multimedia import read_image_metadata
from bulonator.nucleo.red import download
from bulonator.nucleo.util import HttpError, sha256_file
from PIL import Image, ImageOps

from .config import MAX_DURATION, MAX_FILE, MAX_TEXT, Pause
from .network import browser_text, check_url, guard_connections
from .payload import identify, read_json, write_json
from .visual import remember


def _av(tool: str, source: Path, *params: str):
    formats = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,ogg,wav,flac,mp3,aac,image2,heif,avif"
    args = [tool, "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", formats]
    if tool == "ffmpeg":
        args += ["-nostdin", "-y", "-threads", "2"]
    args += ["-i", str(source), *params]
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=160).stdout


def _transcribe(path: Path, model: Path):
    if not model.is_file():
        return ""
    from pywhispercpp.model import Model

    whisper = Model(
        str(model),
        n_threads=4,
        print_timestamps=False,
        print_progress=False,
        print_realtime=False,
        print_special=False,
        language="auto",
    )
    segments = whisper.transcribe(str(path))
    return " ".join(s.text.strip() for s in segments).strip()[:MAX_TEXT]


def _photo(source: Path, folder: Path) -> dict:
    result = {}
    if source.suffix == ".heic":
        png = folder / "convertida.png"
        _av("ffmpeg", source, "-frames:v", "1", str(png))
        source = png
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(source, formats=["PNG", "JPEG", "GIF", "WEBP", "AVIF"]) as image:
            if image.width * image.height > 42_000_000:
                raise ValueError("Reduce la resolución de la imagen.")
            result["resolucion"] = list(image.size)
            if getattr(image, "is_animated", False):
                result["limitacion"] = "La imagen está animada. Solo se ha extraído el primer fotograma."
            sample = ImageOps.exif_transpose(image)
            sample.thumbnail((2100, 2100))
            sample.convert("RGB").save(folder / "imagen.jpg", quality=94)
    # Conservar solo indicios técnicos relevantes, sin texto EXIF, ubicaciones ni números de serie.
    try:
        meta = read_image_metadata(source)
        for key in ("indicios_ia_en_metadatos", "nota_ia", "c2pa"):
            if key in meta:
                result[key] = meta[key]
    except (OSError, ValueError):
        pass
    return result


def _scene_changes(source: Path) -> list:
    """Localizar cortes candidatos. Una transición normal también puede dar una puntuación alta."""
    try:
        rows = _av(
            "ffmpeg",
            source,
            "-an",
            "-vf",
            r"fps=4,scale=160:-2,select=gt(scene\,0.40),metadata=print:key=lavfi.scene_score:file=-",
            "-frames:v",
            "10",
            "-f",
            "null",
            "-",
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [float(s) for s in re.findall(rb"pts_time:\s*([0-9.]+)", rows)[:10]]


def _clip(source: Path, folder: Path, model: Path | None) -> dict:
    probe = json.loads(_av("ffprobe", source, "-print_format", "json", "-show_format", "-show_streams"))
    duration = float(probe.get("format", {}).get("duration") or 0)
    if not math.isfinite(duration) or not 0 < duration <= MAX_DURATION:
        raise Pause(
            "contexto", "La duración no se pudo comprobar o supera los 15 minutos. Adjunta un fragmento."
        )
    streams = probe.get("streams", [])
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    audio = any(s.get("codec_type") == "audio" for s in streams)
    if not video and not audio:
        raise ValueError("El archivo no contiene vídeo ni audio.")
    out = {"duracion_s": round(duration, 2), "tipo": "Vídeo" if video else "Audio"}
    if video:
        if video["width"] * video["height"] > 34_000_000:
            raise ValueError("Resolución de vídeo demasiado alta.")
        # Extraer por tiempo para no depender de una velocidad de fotogramas constante.
        count = 12 if model is not None else 48
        rate = count / duration
        _av(
            "ffmpeg",
            source,
            "-an",
            "-vf",
            f"fps={rate:.7f}:round=up,scale=640:640:force_original_aspect_ratio=decrease",
            "-frames:v",
            str(count),
            "-q:v",
            "3",
            str(folder / "fotograma-%02d.jpg"),
        )
        snaps = sorted(folder.glob("fotograma-*.jpg"))
        if not snaps:
            raise ValueError("No se pudieron leer los fotogramas.")
        out["intervalo_fotogramas_s"] = round(1 / rate, 3)
        if model is None:
            return out
        out["cambios_de_plano_s"] = _scene_changes(source)
        sheet = Image.new("RGB", (4 * 365, ((len(snaps) + 3) // 4) * 295))
        for i, snap in enumerate(snaps):
            with Image.open(snap) as im:
                im.thumbnail((363, 293))
                sheet.paste(im, ((i % 4) * 365, (i // 4) * 295))
        sheet.save(folder / "resumen.jpg", quality=90)
    if model is None:
        raise ValueError("La comparación necesita imágenes o vídeo.")
    if audio:
        wav = folder / "voz.wav"
        _av(
            "ffmpeg",
            source,
            "-t",
            str(MAX_DURATION),
            "-vn",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(wav),
        )
        try:
            out["transcripcion_automatica"] = _transcribe(wav, model)
        except (ImportError, OSError, RuntimeError, ValueError):
            out["transcripcion_automatica"] = ""
        if not out["transcripcion_automatica"]:
            out["limitacion"] = "No se ha podido transcribir la pista de audio. No inferir lo que se dice."
    else:
        out["limitacion"] = "El archivo no tiene pista de audio."
    return out


def describe(source: Path, case: Path, number: int, voice: Path) -> dict:
    if not stat.S_ISREG(source.lstat().st_mode) or source.stat().st_size > MAX_FILE:
        raise ValueError("El adjunto no es un archivo válido.")
    with source.open("rb") as f:
        kind, ext = identify(f.read(32))
    folder = case / "media" / f"M{number}"
    folder.mkdir(mode=0o700, exist_ok=True)
    data = {"id": f"M{number}", "tipo": kind, "sha256": sha256_file(source)}
    if kind == "Imagen":
        if ext == "heic" and source.suffix != ".heic":
            source = Path(shutil.copyfile(source, folder / "original.heic"))
        data.update(_photo(source, folder))
    elif kind == "Documento":
        data["texto_pdf"] = (texto_pdf(source.read_bytes()) or "")[:MAX_TEXT]
        if not data["texto_pdf"]:
            raise Pause(
                "contexto", "El PDF no contiene texto legible. Adjunta una captura de la página relevante."
            )
    else:
        data.update(_clip(source, folder, voice))
    data["imagenes"] = [p.relative_to(case).as_posix() for p in sorted(folder.glob("*.jpg"))]
    return data


def _online_video(url: str, raw: Path) -> tuple[dict, list[Path]]:
    """Descargas HTTP directas de la plataforma, sin cuentas, listas ni descargadores externos."""
    import yt_dlp

    def limit(d):
        if d.get("downloaded_bytes", 0) > MAX_FILE:
            raise ValueError("El vídeo es demasiado grande.")

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "playlistend": 1,
        "max_filesize": MAX_FILE,
        "progress_hooks": [limit],
        "cachedir": False,
        "socket_timeout": 12,
        "retries": 1,
        "fragment_retries": 0,
        "fixup": "never",
        "enable_file_urls": False,
        "js_runtimes": {},
        "remote_components": set(),
        "format": "best[protocol=https][vcodec!=none][acodec!=none]/best[protocol=https]",
        "match_filter": lambda info, **kw: (
            "Duración excesiva" if (info.get("duration") or 0) > MAX_DURATION else None
        ),
        "outtmpl": str(raw / "video.%(ext)s"),
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        item = ydl.extract_info(url, download=True)
    if not item:
        raise ValueError("No se ha recuperado el vídeo.")
    data = {
        "titulo": item.get("title"),
        "texto": (item.get("description") or "")[:10000],
        "fecha_publicacion": item.get("upload_date"),
    }
    return data, [p for p in raw.glob("video.*") if p.suffix in (".mp4", ".webm", ".mov", ".m4v")]


def _link(url: str, case: Path, browsers: Path):
    check_url(url, resolve=True)
    platform = nucleo.detect_platform(url)
    data, media = {}, []
    raw = case / "captura_raw"
    if MEDIA_EXT.search(urlsplit_path(url)):
        media.append(Path(download(url, raw, "enlace", max_bytes=MAX_FILE)["archivo"]))
    else:
        if platform in {"youtube", "video", "instagram", "facebook", "tiktok"}:
            try:
                data, media = _online_video(url, raw)
            except Exception:  # noqa: BLE001 - la captura opcional conserva el resto del material.
                data["limitacion"] = "No se ha podido descargar el vídeo público."
            if not media:
                data["limitacion"] = "No se ha recuperado la grabación. Solicita el archivo si es esencial."
        else:
            cap = nucleo.capturar(url, case, sin_media=True, sin_archivo=True, archivar=False)
            data = {
                k: cap[k] for k in ("titulo", "texto", "fecha_publicacion", "medio", "url_final") if cap.get(k)
            }
            for item in cap.get("media", [])[:2]:
                if item.get("archivo"):
                    path = Path(item["archivo"]).resolve()
                    if path.is_relative_to(case / "media"):
                        media.append(path)
                elif item.get("url") and item.get("tipo") == "imagen":
                    try:
                        pic = download(
                            check_url(item["url"], resolve=True),
                            raw,
                            f"imagen{len(media)}",
                            max_bytes=8 * 1024 * 1024,
                            timeout=15,
                        )
                        media.append(Path(pic["archivo"]))
                    except (ValueError, HttpError):
                        pass
        needs_text = not media and len(data.get("texto") or "") < 160
        web_page = platform not in {"youtube", "video", "instagram", "facebook", "tiktok"}
        if needs_text or (web_page and browsers.is_dir() and not urlsplit_path(url).lower().endswith(".pdf")):
            try:
                screenshot = case / "media" / "vista-web.jpg"
                text, final, title = browser_text(url, browsers, screenshot=screenshot)
                if screenshot.is_file():
                    data["vista_web"] = sha256_file(screenshot)
                if needs_text and len(text) > len(data.get("texto") or ""):
                    data.update(texto=text, url_final=final, titulo=title, metodo="Chromium")
            except Exception:  # noqa: BLE001 - la captura opcional conserva el resto del material.
                if needs_text:
                    data.setdefault("limitacion", "No se pudo ampliar la captura con el navegador.")
    data["plataforma"] = platform
    data["texto"] = (data.get("texto") or "")[:30000]
    return data, media


def urlsplit_path(url):
    from urllib.parse import urlsplit

    return urlsplit(url).path


def prepare(attempt: Path, voice: Path, browsers: Path):
    case = attempt / "trabajo"
    for path in SUBCARPETAS:
        (case / path).mkdir(mode=0o700, parents=True, exist_ok=True)
    incoming = read_json(attempt / "entrada.json")
    url = incoming["url"]
    cap = {
        "entrada": url or "Contenido aportado",
        "plataforma": "archivo_local" if incoming["files"] else "texto",
        "mensaje": incoming["text"],
        "contexto": incoming["context"],
        "recibido": incoming["received"],
        "media": [],
        "avisos": [],
    }
    if incoming.get("previous"):
        cap["verificacion_anterior"] = incoming["previous"]
    sources = [attempt.parent / "entrada" / item["name"] for item in incoming["files"]]
    if url:
        try:
            extra, files = _link(url, case, browsers)
            cap.update(extra)
            sources.extend(files)
        except (HttpError, OSError, ValueError):
            cap["avisos"].append("Enlace inaccesible. No se ha comprobado el contenido original.")
        if not sources and not cap.get("texto") and not cap["mensaje"]:
            raise Pause(
                "contexto", "No pude leer el enlace. Añade el texto o una captura con el mensaje original."
            )
    for i, path in enumerate(sources, 1):
        try:
            info = describe(path, case, i, voice)
        except Exception as exc:
            if isinstance(exc, Pause):
                raise
            if i <= len(incoming["files"]):
                raise Pause(
                    "contexto", "No pude leer un adjunto. Prueba otro formato o aporta una captura."
                ) from exc
            cap["avisos"].append("Un archivo enlazado no se pudo analizar.")
            continue
        if info["tipo"] == "Audio" and not info.get("transcripcion_automatica") and not incoming["text"]:
            raise Pause(
                "contexto", "No se entiende el audio. Añade una transcripción o un fragmento más claro."
            )
        original = i <= len(incoming["files"]) or (url and MEDIA_EXT.search(urlsplit_path(url)))
        if info["tipo"] in ("Vídeo", "Imagen"):
            info["verificar_imagen"] = bool(original or info["tipo"] == "Vídeo")
        if info["imagenes"] and original and i <= 4:
            # Solo una vista reducida por adjunto pasa a la web, nunca sus metadatos ni el archivo bruto.
            preview = case / "media" / f"vista-M{i}.jpg"
            with Image.open(case / info["imagenes"][0]) as img:
                img.thumbnail((1280, 1280))
                img.convert("RGB").save(preview, format="JPEG", quality=82)
            info["vista"] = sha256_file(preview)
        cap["media"].append(info)
    if not (cap.get("texto") or cap["mensaje"] or cap["media"]):
        raise Pause("contexto", "No hay suficiente material. Pega el mensaje original o adjunta una captura.")
    text = "\n\n".join(
        filter(
            None,
            [
                cap.get("titulo"),
                cap.get("texto"),
                cap["mensaje"],
                *(m.get("transcripcion_automatica") or m.get("texto_pdf") for m in cap["media"]),
            ],
        )
    )
    nucleo.RegistroPaginas(case).registrar(
        url or "captura://entrada", text, "captura", titulo="Material recibido"
    )
    write_json(case / "captura.json", cap)
    if not incoming.get("previous"):
        remember(case, cap["media"])
    # No hace falta que Claude pueda leer los datos brutos de descarga.
    shutil.rmtree(case / "captura_raw", ignore_errors=True)


if __name__ == "__main__":
    os.umask(0o077)
    guard_connections()
    try:
        prepare(*(Path(a) for a in sys.argv[1:]))
    except Pause as pause:
        print(json.dumps({"state": pause.state, "message": pause.message}))
        sys.exit(2)
