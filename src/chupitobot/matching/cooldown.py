"""Estado de cooldown por (regla, persona). Solo en memoria, a propósito."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

from chupitobot.matching.matcher import CompiledRule

# Cada cuántas llamadas a `mark` se barre el diccionario en busca de entradas ya expiradas.
# La clave ahora es (rule_id, user_id) en vez de rule_id, así que el diccionario ya no tiene
# como mucho una entrada por regla: en un grupo grande y activo crece con reglas por personas
# mientras el proceso viva. Un `dict` no encoge solo al comparar `is_active`, así que sin
# esto la memoria solo sube.
#
# La purga es oportunista dentro de `mark` en vez de un job aparte: no hace falta más
# maquinaria para un problema de este tamaño. Y es amortizada, no en cada mensaje: barrer
# el diccionario entero es O(n) en el número de entradas vivas, y con miles de pares
# (regla, persona) hacerlo en la ruta caliente de cada mensaje penalizaría a todo el grupo
# por una limpieza que no necesita ser inmediata (las entradas expiradas son inertes: no
# hacen `is_active` devolver mal ningún resultado, solo ocupan memoria). Contando las
# llamadas a `mark` y barriendo solo una de cada `_PURGA_CADA`, el coste O(n) se reparte
# entre muchos mensajes: el coste amortizado por mensaje es O(n / _PURGA_CADA).
_PURGA_CADA = 256


class CooldownTracker:
    """Recuerda cuándo expira el cooldown de cada (regla, persona)."""

    __slots__ = ("_clock", "_marcas_desde_purga", "_vence")

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        # Valor: instante en que deja de estar activo, no el instante en que se marcó, para
        # no repetir la suma en cada `is_active`.
        self._vence: dict[tuple[int, int], float] = {}
        self._marcas_desde_purga = 0

    def is_active(self, rule: CompiledRule, user_id: int) -> bool:
        if rule.cooldown_s <= 0:
            return False
        vence = self._vence.get((rule.rule_id, user_id))
        return vence is not None and self._clock() < vence

    def mark(self, rule: CompiledRule, user_id: int) -> None:
        if rule.cooldown_s > 0:
            self._vence[(rule.rule_id, user_id)] = self._clock() + rule.cooldown_s

        self._marcas_desde_purga += 1
        if self._marcas_desde_purga >= _PURGA_CADA:
            self._purgar_expiradas()
            self._marcas_desde_purga = 0

    def _purgar_expiradas(self) -> None:
        ahora = self._clock()
        expiradas = [clave for clave, vence in self._vence.items() if ahora >= vence]
        for clave in expiradas:
            del self._vence[clave]

    def forget(self, rule_id: int) -> None:
        """Borra el estado de cooldown de una regla borrada, sea quien sea la persona."""
        claves = [clave for clave in self._vence if clave[0] == rule_id]
        for clave in claves:
            del self._vence[clave]


def pick_reaction(
    matches: Sequence[CompiledRule], tracker: CooldownTracker, user_id: int
) -> CompiledRule | None:
    """La primera regla que no esté en cooldown para esta persona, o None si todas lo están.

    Pasar el turno en lugar de callarse evita que una regla muy popular silencie al resto.
    """
    for regla in matches:
        if not tracker.is_active(regla, user_id):
            return regla
    return None
