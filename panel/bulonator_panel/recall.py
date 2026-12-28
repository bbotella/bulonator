"""Avisos privados de posibles coincidencias. Nunca adjudican una calificación al caso nuevo."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .config import DAY
from .editorial import approved_decision
from .evidence import audited_evidence
from .payload import read_json

COMMON = frozenset(
    (  # noqa: SIM905
        "para como sobre entre porque este esta estos estas desde hasta tambien hace dice todo todos tiene "
        "solo algo cuando donde cual quien siempre ahora segun puede mensaje bulo noticia video imagen captura "
        "reenviado verdad mira reenvia comparte falso verdadera verificar cierto puedes comprobar esto foto "
        "saber aqui enlace gracias real recibido grupo parece"
    ).split()
)
TRACKING = {"fbclid", "gclid", "mc_eid", "mc_cid", "igshid"}
TIME = re.compile(
    r"\b(hoy|ayer|mañana|ahora|esta semana|este mes|este año|este finde|este sábado|última hora)\b"
)


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text or "").casefold().split())


def tokens(text: str) -> list[str]:
    """Términos para localizar candidatos. Conservar cifras y negaciones."""
    norm = unicodedata.normalize("NFD", normalized(text))
    plain = "".join(c for c in norm if not unicodedata.combining(c))
    words = re.findall(r"\w+", re.sub(r"https?://\S+", " ", plain))
    return list(
        dict.fromkeys(
            hashlib.sha256(w.encode()).hexdigest()[:16]
            for w in words
            if w not in COMMON and (len(w) >= 4 or w.isdecimal() or w in ("no", "sin", "mas", "iva", "ue"))
        )
    )[:80]


def address(url: str) -> str:
    if not url or not url.lower().startswith(("http://", "https://")):
        return ""
    p = urlsplit(url)
    query = [
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING
    ]
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or "/", urlencode(query), p.fragment))


def query(case: Path, *, include_media=True, report=None) -> dict:
    cap = read_json(case / "captura.json")
    texts = [cap.get("mensaje"), cap.get("titulo"), (cap.get("texto") or "")[:1300]]
    if report:
        texts.extend([report.get("afirmacion_central"), report.get("titular")])
        texts.extend(a.get("texto") for a in report.get("afirmaciones", [])[:5])
    for media in cap.get("media", []):
        texts.append((media.get("transcripcion_automatica") or media.get("texto_pdf") or "")[:1300])
    terms = [tokens(t) for t in texts if t]
    hints = {}
    if include_media and (case / "media/memoria.json").is_file():
        hints = read_json(case / "media/memoria.json")
    message = normalized(cap.get("mensaje"))
    context = normalized(cap.get("contexto"))
    return {
        "message": message,
        "context": context,
        "url": address(cap.get("entrada")),
        "content": hashlib.sha256(normalized(cap.get("texto")).encode()).hexdigest(),
        "files": [
            m["sha256"]
            for m in cap.get("media", [])
            if m.get("sha256") and m.get("verificar_imagen", m.get("tipo") != "Imagen" or m.get("vista"))
        ]
        if include_media
        else [],
        "terms": [t for t in terms + hints.get("words", []) if len(t) >= 4],
        "visual": hints.get("visual", []),
    }


def similar_text(a: list, b: list) -> bool:
    for left in map(set, a):
        for right in map(set, b):
            overlap = len(left & right)
            small, large = sorted((len(left), len(right)))
            if overlap >= 4 and overlap >= 0.78 * small and (overlap >= 0.54 * large or overlap >= 7):
                return True
    return False


def similar_image(a: list, b: list) -> bool:
    for x in a:
        for y in b:
            if abs(x["ratio"] - y["ratio"]) > 0.08 or abs(x["mean"] - y["mean"]) > 24:
                continue
            if (int(x["bits"], 16) ^ int(y["bits"], 16)).bit_count() <= 11:
                return True
    return False


def match(a: dict, b: dict) -> str:
    if a["url"] and a["url"] == b["url"]:
        return "link"
    if (
        a["message"]
        and a["message"] == b["message"]
        and (len(tokens(a["message"])) >= 4 or not any((a["url"], b["url"], a["files"], b["files"])))
    ):
        return "message"
    if set(a["files"]) & set(b["files"]):
        return "file"
    if similar_image(a["visual"], b["visual"]):
        return "visual"
    if similar_text(a["terms"], b["terms"]):
        return "topic"
    return ""


def related(store, key: str, lookup: dict) -> list:
    """No crea un índice independiente que sobreviva al borrado o la caducidad."""
    from .store import now

    stamp = now()
    with store.connect() as db:
        rows = db.execute(
            "SELECT c.id,c.created,c.attempt,a.ended,c.media_expired,a.report FROM cases c "
            "JOIN attempts a ON a.case_id=c.id AND a.number=c.attempt "
            "WHERE c.id<>? AND c.state='listo' AND c.expires>? AND a.report IS NOT NULL "
            "ORDER BY a.ended DESC",
            (key, stamp),
        ).fetchall()
    results = []
    for row in rows:
        try:
            report = json.loads(row["report"])
            directory = store.attempt_dir(row)
            case = directory / "trabajo"
            keep = not row["media_expired"] and stamp < row["created"] + 7 * DAY
            earlier = query(case, include_media=keep, report=report)
            reason = match(lookup, earlier)
            if not reason:
                continue
            audit = approved_decision(case, report)
            audited_evidence(case, report, audit)
            changed = any(lookup[k] != earlier[k] for k in ("message", "context", "url", "content", "files"))
            dated = bool(TIME.search(lookup["message"] + " " + lookup["context"]))
            caution = (
                "changed"
                if changed or reason in ("visual", "topic")
                else "time"
                if dated or stamp - row["ended"] > 7 * DAY
                else "same"
            )
            results.append(
                {
                    "id": row["id"],
                    "attempt": row["attempt"],
                    "date": row["ended"],
                    "reason": reason,
                    "title": report["titular"],
                    "verdict": report["calificacion"],
                    "caution": caution,
                }
            )
        except (OSError, KeyError, TypeError, ValueError, AttributeError):
            continue
    results.sort(key=lambda hit: (hit["caution"] != "same", hit["reason"] in ("topic", "visual")))
    return results[:3]
