"""Descriptores de aspecto y lectura local. Un parecido no demuestra origen ni manipulación."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from bulonator.nucleo.red import download
from bulonator.nucleo.util import sha256_file
from PIL import Image, ImageStat

from .config import MAX_FILE
from .network import check_url
from .payload import identify, read_json, write_json
from .recall import tokens


def appearance(file: Path) -> dict | None:
    with Image.open(file) as im:
        tiny = im.convert("L").resize((9, 9), Image.Resampling.LANCZOS)
        ratio = round(im.width / im.height, 3)
    stats = ImageStat.Stat(tiny)
    if stats.stddev[0] < 12:
        return None
    bits = 0
    for y in range(8):
        for x in range(8):
            current = tiny.getpixel((x, y))
            for neighbor in ((x + 1, y), (x, y + 1)):
                bits = (bits << 1) | int(current > tiny.getpixel(neighbor))
    if not 10 <= bits.bit_count() <= 118:
        return None
    return {"bits": f"{bits:032x}", "mean": round(stats.mean[0]), "ratio": ratio}


def read_words(image: Path) -> list:
    routine = Path(__file__).with_name("ocr")
    if not routine.is_file():
        return []
    try:
        done = subprocess.run(
            [str(routine), str(image)], stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=True
        )
        return tokens(done.stdout.decode("utf-8")[:3000])
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return []


def frames(case: Path, item: dict) -> list[Path]:
    return [case / n for n in item["imagenes"] if Path(n).name != "resumen.jpg"]


def remember(case: Path, media: list):
    visual, words = [], []
    for item in media:
        if item["tipo"] not in ("Imagen", "Vídeo") or not item.get("verificar_imagen", True):
            continue
        images = frames(case, item)
        for pic in images[:: max(1, len(images) // 4)][:4]:
            if shape := appearance(pic):
                visual.append(shape)
        if images and item["tipo"] == "Imagen" and (terms := read_words(images[0])):
            words.append(terms)
    # Se borra con las vistas privadas a los siete días. No forma parte de la biblioteca de Claude.
    if visual or words:
        write_json(case / "media" / "memoria.json", {"words": words, "visual": visual})


def nearest(submitted: list[Path], candidate: list[Path]) -> dict:
    """Busca fotogramas parecidos en orden. Los tiempos son de muestreo, nunca de edición."""
    a, b = ([appearance(path) for path in images] for images in (submitted, candidate))
    matches = []
    for i, x in enumerate(a):
        if not x:
            continue
        for j, y in enumerate(b):
            if not y or abs(x["mean"] - y["mean"]) > 32:
                continue
            distance = (int(x["bits"], 16) ^ int(y["bits"], 16)).bit_count()
            matches.append((distance, i, j))
    if not matches:
        return {"a": 0, "b": 0, "ordenadas": 0, "aspecto": "sin suficientes detalles"}
    best, left, right = min(matches)
    # Subsecuencia creciente con fotogramas distintos. Una sola coincidencia no determina un recorte.
    pairs = sorted((i, j) for d, i, j in matches if d <= 13)
    chains = {}
    for i, j in pairs:
        chains[i, j] = 1 + max((n for (x, y), n in chains.items() if x < i and y < j), default=0)
    return {
        "a": left,
        "b": right,
        "ordenadas": max(chains.values(), default=0),
        "aspecto": "parecido visual" if best <= 13 else "sin coincidencia clara",
    }


def compare(case: Path, label: str, url: str, browsers: Path) -> dict:
    """Descarga solo el candidato público a una carpeta temporal. Nunca envía material recibido."""
    from bulonator.nucleo.captura import MEDIA_EXT
    from bulonator.nucleo.caso import SUBCARPETAS

    from .intake import _clip, _link, _photo, urlsplit_path

    if not re.fullmatch(r"M[1-6]", label):
        raise ValueError("Identificador de medio no válido.")
    media = read_json(case / "captura.json")["media"]
    item = next((m for m in media if m["id"] == label and m["tipo"] in ("Vídeo", "Imagen")), None)
    if not item or not (submitted := frames(case, item)):
        raise ValueError("Falta la imagen de origen.")
    url = check_url(url, resolve=True)
    with tempfile.TemporaryDirectory(dir=case.parent, prefix=".comparar-") as tmp:
        folder = Path(tmp)
        for sub in SUBCARPETAS:
            (folder / sub).mkdir(mode=0o700, parents=True, exist_ok=True)
        if MEDIA_EXT.search(urlsplit_path(url)):
            files = [Path(download(url, folder, "publico", max_bytes=MAX_FILE, timeout=30)["archivo"])]
        else:
            _, files = _link(url, folder, browsers)
        if not files:
            raise ValueError("No hay material público comparable.")
        options = []
        for n, file in enumerate(files[:2]):
            with file.open("rb") as f:
                kind, ext = identify(f.read(32))
            if kind not in ("Vídeo", "Imagen"):
                continue
            dest = folder / f"version-{n}"
            dest.mkdir()
            if ext == "heic":
                file = file.rename(dest / "version.heic")
            meta = _photo(file, dest) if kind == "Imagen" else _clip(file, dest, None)
            other = sorted(dest.glob("*.jpg"))
            if not other:
                continue
            match = nearest(submitted, other)
            options.append((match, kind, meta, other, sha256_file(file)))
        if not options:
            raise ValueError("No se pudo extraer una versión comparable.")
        match, kind, meta, other, digest = max(options, key=lambda x: x[0]["ordenadas"])
        output = {
            "id": label,
            "origen_candidato": url,
            "tipo": kind,
            "misma_huella": digest == item["sha256"],
            "aspecto": match["aspecto"],
            "pares_en_orden": match["ordenadas"],
            "duracion_recibida": item.get("duracion_s"),
            "duracion_publica": meta.get("duracion_s"),
            "limite": "Muestras aproximadas. El parecido, una diferencia de duración o un corte no demuestran manipulación, procedencia ni fecha.",
            "vistas": {},
        }
        for side, pics, index, info in (("A", submitted, match["a"], item), ("B", other, match["b"], meta)):
            code = side + label[1:]
            target = case / "media" / f"vista-{code}.jpg"
            with Image.open(pics[index]) as img:
                img.thumbnail((980, 980))
                img.convert("RGB").save(target, quality=85)
            output["vistas"][code] = {
                "archivo": target.relative_to(case).as_posix(),
                "sha256": sha256_file(target),
                "segundo": round(index * info["intervalo_fotogramas_s"], 2)
                if info.get("intervalo_fotogramas_s")
                else None,
            }
        write_json(case / f"contraste-{label}.json", output)
        return output
