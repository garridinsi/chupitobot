from telegram.constants import InlineKeyboardMarkupLimit

from chupitobot.emoji import ALLOWED_EMOJI
from chupitobot.handlers.panel.emoji_keyboard import construir_teclado_emoji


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
