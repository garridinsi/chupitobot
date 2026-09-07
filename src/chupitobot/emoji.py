"""Los 73 emoji que Telegram admite como reacción de un bot.

Se toman de telegram.constants, nunca de una lista escrita a mano: si Telegram amplía el
conjunto, el bot lo hereda al actualizar la librería.
"""

from telegram.constants import ReactionEmoji

ALLOWED_EMOJI: tuple[str, ...] = tuple(str(e) for e in ReactionEmoji)
_PERMITIDOS = frozenset(ALLOWED_EMOJI)


def is_allowed(emoji: str) -> bool:
    return emoji in _PERMITIDOS
