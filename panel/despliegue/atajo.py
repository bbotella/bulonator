"""Crea el atajo de la hoja de compartir de iOS, listo para firmar en macOS."""

from __future__ import annotations

import argparse
import plistlib
import re
from pathlib import Path
from uuid import uuid4


def action(name, **params):
    params.setdefault("UUID", str(uuid4()).upper())
    return {"WFWorkflowActionIdentifier": f"is.workflow.actions.{name}", "WFWorkflowActionParameters": params}


def ref(kind, **params):
    return {"WFSerializationType": "WFTextTokenAttachment", "Value": {"Type": kind, **params}}


def workflow(origin: str):
    if not re.fullmatch(r"https://[a-z0-9][a-z0-9.-]*\.[a-z]+", origin):
        raise ValueError("Indica solo el dominio HTTPS del panel.")
    url = action("url", WFURLActionURL=origin + "/#pegar")
    link = ref("ActionOutput", OutputUUID=url["WFWorkflowActionParameters"]["UUID"], OutputName="URL")
    return {
        "WFWorkflowName": "Verificar con Bulonator",
        "WFWorkflowTypes": ["ActionExtension"],
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 1440408063, "WFWorkflowIconGlyphNumber": 59678},
        "WFWorkflowImportQuestions": [],
        "WFWorkflowInputContentItemClasses": [
            "WFStringContentItem",
            "WFURLContentItem",
            "WFImageContentItem",
            "WFSafariWebPageContentItem",
        ],
        "WFWorkflowActions": [
            action("setclipboard", WFInput=ref("ExtensionInput"), WFLocalOnly=True),
            url,
            action("openurl", WFInput=link),
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origen", required=True)
    parser.add_argument("salida", type=Path)
    args = parser.parse_args()
    shortcut = workflow(args.origen)
    with args.salida.open("xb") as file:
        plistlib.dump(shortcut, file, fmt=plistlib.FMT_BINARY, sort_keys=False)
