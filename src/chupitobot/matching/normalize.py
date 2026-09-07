"""Normalización de texto. Funciones puras, sin estado y sin E/S."""

from __future__ import annotations

import re
import unicodedata

# 'ñ' y 'ç' son letras propias, no letras con adorno. Se cambian por caracteres de uso
# privado antes de descomponer, y se restauran después, para que NFKD no las convierta en
# 'n' y 'c'. Sin esto, 'año' y 'ano' serían la misma palabra.
# \ue000 y \ue001 son de uso privado: no aparecen en texto real.
_PROTEGIDAS = {"ñ": "\ue000", "ç": "\ue001"}
_RESTAURAR = {sentinela: letra for letra, sentinela in _PROTEGIDAS.items()}

_ANCHO_CERO = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))

# Letras y dígitos Unicode, excluyendo el guion bajo.
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


def normalize(text: str) -> str:
    """Minúsculas, sin diacríticos (salvo ñ y ç) y sin caracteres de ancho cero."""
    texto = text.translate(_ANCHO_CERO).casefold()
    for letra, sentinela in _PROTEGIDAS.items():
        texto = texto.replace(letra, sentinela)
    descompuesto = unicodedata.normalize("NFKD", texto)
    sin_marcas = "".join(c for c in descompuesto if not unicodedata.combining(c))
    for sentinela, letra in _RESTAURAR.items():
        sin_marcas = sin_marcas.replace(sentinela, letra)
    return sin_marcas


def normalize_tokens(text: str) -> list[str]:
    """Divide en palabras normalizadas. Los emoji y la puntuación no son palabras."""
    return _TOKEN.findall(normalize(text))


def normalize_phrase(phrase: str) -> str:
    """Forma canónica de una frase configurada por el admin, para guardar y comparar."""
    return " ".join(normalize_tokens(phrase))
