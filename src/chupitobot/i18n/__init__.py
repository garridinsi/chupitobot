"""Cadenas de cara al usuario. Ninguna se escribe directamente en el código."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Final

logger = logging.getLogger(__name__)

IDIOMAS: Final[tuple[str, ...]] = ("es", "en")
IDIOMA_POR_DEFECTO: Final[str] = "en"

_DIRECTORIO = Path(__file__).parent
_CADENAS: Final[dict[str, dict[str, str]]] = {
    idioma: json.loads((_DIRECTORIO / f"{idioma}.json").read_text(encoding="utf-8"))
    for idioma in IDIOMAS
}


def resolve_language(code: str | None) -> str:
    """'es-ES' → 'es'. Cualquier idioma que no hablemos → inglés."""
    if not code:
        return IDIOMA_POR_DEFECTO
    base = code.split("-", 1)[0].lower()
    return base if base in IDIOMAS else IDIOMA_POR_DEFECTO


def t(key: str, lang: str | None, **kwargs: object) -> str:
    idioma = resolve_language(lang)
    plantilla = _CADENAS[idioma].get(key)
    if plantilla is None:
        # Devolver la clave en lugar de reventar: una cadena que falta no debe tirar un
        # handler. El test de paridad de claves impide que llegue a producción.
        logger.error("Cadena i18n inexistente: %s", key)
        return key
    try:
        return plantilla.format(**kwargs)
    except (KeyError, IndexError):
        logger.error("Faltan parámetros para la cadena i18n %s", key)
        return plantilla
