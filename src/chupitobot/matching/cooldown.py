"""Estado de cooldown por regla. Solo en memoria, a propósito."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Sequence

from chupitobot.matching.matcher import CompiledRule


class CooldownTracker:
    """Recuerda cuándo reaccionó cada regla por última vez."""

    __slots__ = ("_clock", "_ultima")

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._ultima: dict[int, float] = {}

    def is_active(self, rule: CompiledRule) -> bool:
        if rule.cooldown_s <= 0:
            return False
        ultima = self._ultima.get(rule.rule_id)
        return ultima is not None and (self._clock() - ultima) < rule.cooldown_s

    def mark(self, rule: CompiledRule) -> None:
        self._ultima[rule.rule_id] = self._clock()

    def forget(self, rule_id: int) -> None:
        self._ultima.pop(rule_id, None)

    def forget_many(self, rule_ids: Iterable[int]) -> None:
        for rule_id in rule_ids:
            self.forget(rule_id)


def pick_reaction(
    matches: Sequence[CompiledRule], tracker: CooldownTracker
) -> CompiledRule | None:
    """La primera regla que no esté en cooldown, o None si todas lo están.

    Pasar el turno en lugar de callarse evita que una regla muy popular silencie al resto.
    """
    for regla in matches:
        if not tracker.is_active(regla):
            return regla
    return None
