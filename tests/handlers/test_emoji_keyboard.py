from dataclasses import dataclass
from typing import Any, cast

from telegram import ReactionTypeCustomEmoji, ReactionTypeEmoji
from telegram.constants import InlineKeyboardMarkupLimit

from chupitobot.emoji import ALLOWED_EMOJI
from chupitobot.handlers.panel.emoji_keyboard import construir_teclado_emoji, emojis_permitidos_en


def test_los_73_emoji_caben_en_un_solo_teclado_sin_paginar() -> None:
    teclado = construir_teclado_emoji(ALLOWED_EMOJI, "em:", "es")
    botones = [b for fila in teclado.inline_keyboard for b in fila]
    assert len(botones) == len(ALLOWED_EMOJI) + 1  # +1 el de cancelar
    assert len(botones) <= InlineKeyboardMarkupLimit.TOTAL_BUTTON_NUMBER


def test_ninguna_fila_pasa_del_maximo_de_botones() -> None:
    teclado = construir_teclado_emoji(ALLOWED_EMOJI, "em:", "es")
    for fila in teclado.inline_keyboard:
        assert len(fila) <= InlineKeyboardMarkupLimit.BUTTONS_PER_ROW


def test_el_callback_data_lleva_el_indice_no_el_emoji() -> None:
    # Los emoji compuestos ocupan hasta 13 bytes en UTF-8 y el callback_data tiene un tope
    # de 64. Mandar el índice y no el carácter deja el margen tranquilo.
    teclado = construir_teclado_emoji(ALLOWED_EMOJI, "em:", "es")
    primero = teclado.inline_keyboard[0][0]
    assert primero.callback_data == "em:0"
    assert len(str(primero.callback_data).encode()) <= 64


def test_solo_pinta_los_emoji_permitidos_que_se_le_pasan() -> None:
    teclado = construir_teclado_emoji(["🍾", "🥴"], "em:", "es")
    botones = [b.text for fila in teclado.inline_keyboard for b in fila]
    assert botones[:2] == ["🍾", "🥴"]


@dataclass
class _BotFalso:
    """Solo lo que `emojis_permitidos_en` necesita: `get_chat` devolviendo algo con
    `available_reactions`.
    """

    reacciones_disponibles: Any = None

    async def get_chat(self, chat_id: int) -> Any:
        return type("C", (), {"available_reactions": self.reacciones_disponibles})()


@dataclass
class _ContextoFalso:
    bot: _BotFalso


async def test_available_reactions_como_tupla_vacia_permite_todos_los_emoji() -> None:
    """El caso real medido en producción: la API omite el campo cuando el grupo no restringe
    nada, y python-telegram-bot convierte ese campo ausente en una tupla vacía, NO en `None`.
    Tratarlo como "ninguna reacción permitida" bloqueaba el panel en el caso normal.
    """
    contexto = _ContextoFalso(bot=_BotFalso(reacciones_disponibles=()))
    permitidos = await emojis_permitidos_en(cast(Any, contexto), 1)
    assert permitidos == list(ALLOWED_EMOJI)


async def test_available_reactions_none_permite_todos_los_emoji() -> None:
    contexto = _ContextoFalso(bot=_BotFalso(reacciones_disponibles=None))
    permitidos = await emojis_permitidos_en(cast(Any, contexto), 1)
    assert permitidos == list(ALLOWED_EMOJI)


async def test_dos_reaction_type_emoji_validos_solo_ofrece_esos_dos() -> None:
    reacciones = [ReactionTypeEmoji(emoji="🍾"), ReactionTypeEmoji(emoji="🥴")]
    contexto = _ContextoFalso(bot=_BotFalso(reacciones_disponibles=reacciones))
    permitidos = await emojis_permitidos_en(cast(Any, contexto), 1)
    # En el orden de ALLOWED_EMOJI, no en el de la lista de entrada.
    assert permitidos == [e for e in ALLOWED_EMOJI if e in {"🍾", "🥴"}]
    assert set(permitidos) == {"🍾", "🥴"}


async def test_reacciones_sin_tipo_emoji_dejan_la_lista_vacia() -> None:
    """Reacciones de emoji personalizado (`ReactionTypeCustomEmoji`) no tienen `.emoji`: tras
    filtrar, no queda ni una utilizable. Este SÍ es el caso de restricción real que el panel
    debe explicar, a diferencia de la lista vacía de arriba.
    """
    reacciones = [ReactionTypeCustomEmoji(custom_emoji_id="123")]
    contexto = _ContextoFalso(bot=_BotFalso(reacciones_disponibles=reacciones))
    permitidos = await emojis_permitidos_en(cast(Any, contexto), 1)
    assert permitidos == []
