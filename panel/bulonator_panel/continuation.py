"""Una continuación conserva pistas, nunca decisiones ni comprobantes de otro intento."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .config import Pause
from .editorial import EDITABLE, MAX_ROUNDS, documents, fingerprint, read
from .payload import read_json

REQUIRED = {"captura", "verificador", "origen"}


def material(cap: dict) -> str:
    """No hacer pasar una web cambiada o una leyenda distinta por el original."""
    fields = (
        "entrada",
        "mensaje",
        "contexto",
        "recibido",
        "verificacion_anterior",
        "titulo",
        "texto",
        "fecha_publicacion",
    )
    data = {field: cap.get(field) for field in fields}
    data["media"] = [(m["id"], m["tipo"], m["sha256"]) for m in cap["media"]]
    return checksum(json.dumps(data, sort_keys=True).encode())


def checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def required_roles(cap: dict) -> set[str]:
    roles = REQUIRED.copy()
    # Solo se excluyen las miniaturas que la captura ha marcado expresamente como contexto.
    if any(
        m["tipo"] in ("Vídeo", "Audio") or (m["tipo"] == "Imagen" and m.get("verificar_imagen") is not False)
        for m in cap["media"]
    ):
        roles.add("multimedia")
    return roles


def validate_seed(seed: dict):
    files = seed["files"]
    if not isinstance(files, dict) or not 1 <= len(files) <= 130:
        raise ValueError("Número de documentos no válido.")
    total = 0
    for name, info in files.items():
        if not (EDITABLE.fullmatch(name) or name == "03-auditoria.md"):
            raise ValueError("Documento ajeno al borrador.")
        if type(info["size"]) is not int or not 0 < info["size"] <= 400_000:
            raise ValueError("Documento fuera de los límites.")
        total += info["size"]
    if total > 6 * 1024 * 1024 or "03-auditoria.md" not in files:
        raise ValueError("El borrador no se puede recuperar.")


def plan(attempt: Path, payload: dict, state: str, *, inherited=()) -> dict | None:
    """Solo correcciones firmadas de la entrada seleccionada. No acepta un veto ni un texto suelto."""
    if state not in ("revision", "listo"):
        return None
    try:
        if read_json(attempt / "entrada.json") != payload:
            return None
        case = attempt / "trabajo"
        capture = read_json(case / "captura.json")
        steps = [
            e
            for line in read(attempt, "actividad.jsonl").splitlines()
            if not (e := json.loads(line))["diagnostico"]
        ]
        n = len(steps) // 2
        if (
            not 1 <= n <= MAX_ROUNDS
            or len(steps) != 2 * n
            or not all(e["terminado"] and e["auditoria"] == bool(i % 2) for i, e in enumerate(steps))
        ):
            return None
        roles = required_roles(capture)
        if not roles <= set(steps[0]["agentes"]).union(inherited):
            return None
        decision = read_json(attempt / f"auditoria-{n}" / "dictamen.json")
        if (
            decision["borrador"] != fingerprint(case)
            or decision["ronda"] != n
            or decision["id"] not in steps[-1]["recibos"]
        ):
            return None
        message_only = decision.get("alcance") == "informe" and decision["dictamen"] == "PALANTE"
        if state == "listo" and not message_only or state == "revision" and decision["dictamen"] != "CAMBIOS":
            return None
        files = {}
        for name, path in documents(case).items():
            # La nueva captura y las comparaciones públicas se obtienen de nuevo.
            if name != "03-auditoria.md" and not EDITABLE.fullmatch(name):
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(case.resolve()):
                return None
            raw = path.read_bytes()
            files[name] = {"size": len(raw), "sha256": checksum(raw)}
        seed = {
            "files": files,
            "roles": sorted(roles),
            "material": material(capture),
            "message_only": message_only,
            "source": decision["borrador"],
        }
        validate_seed(seed)
        return seed
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None


def restore(seed: dict, source: Path, case: Path):
    """Importa solo Markdown del intento elegido en el espacio de trabajo recién preparado."""
    try:
        validate_seed(seed)
        capture = read_json(case / "captura.json")
        if seed["material"] != material(capture) or seed["roles"] != sorted(required_roles(capture)):
            raise Pause("revision", "El contenido ha cambiado. Inicia una comprobación completa.")
        for name, info in seed["files"].items():
            path = source / name
            if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
                raise ValueError()
            raw = path.read_bytes()
            if len(raw) != info["size"] or checksum(raw) != info["sha256"]:
                raise ValueError()
            # El auditor nuevo solo ve las notas del intento actual. Las anteriores orientan la corrección.
            dest = case.parent / "pendientes.md" if name == "03-auditoria.md" else case / name
            dest.write_bytes(raw)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Pause("revision", "El borrador anterior ha cambiado. Inicia otra comprobación.") from exc
