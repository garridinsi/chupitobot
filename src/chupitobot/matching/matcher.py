"""Índice invertido de reglas. Función pura, sin estado compartido y sin E/S.

El índice va por token, no por regla, así que el coste de procesar un mensaje depende de su
longitud y no de cuántas reglas tenga el grupo: da igual que el admin tenga 5 palabras o 500.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CompiledRule:
    """Una regla lista para comparar. `cooldown_s` ya viene resuelto (nunca es None)."""

    rule_id: int
    phrase_norm: str
    emoji: str
    position: int
    cooldown_s: int


def _clave(regla: CompiledRule) -> tuple[int, int]:
    return (regla.position, regla.rule_id)


class RuleIndex:
    """Reglas de un grupo indexadas por token."""

    __slots__ = ("_por_token",)

    def __init__(self, rules: Iterable[CompiledRule]) -> None:
        por_token: dict[str, list[CompiledRule]] = {}
        for regla in rules:
            por_token.setdefault(regla.phrase_norm, []).append(regla)
        for bloque in por_token.values():
            bloque.sort(key=_clave)
        self._por_token = por_token

    def __bool__(self) -> bool:
        return bool(self._por_token)

    def match(self, tokens: Iterable[str]) -> list[CompiledRule]:
        """Reglas que casan con estos tokens, ordenadas por posición y sin repetir."""
        encontradas: dict[int, CompiledRule] = {}
        for token in tokens:
            for regla in self._por_token.get(token, ()):
                encontradas[regla.rule_id] = regla
        return sorted(encontradas.values(), key=_clave)
