from chupitobot.emoji import ALLOWED_EMOJI, is_allowed


def test_hay_emoji_y_no_se_repiten() -> None:
    assert len(ALLOWED_EMOJI) >= 70
    assert len(set(ALLOWED_EMOJI)) == len(ALLOWED_EMOJI)


def test_acepta_los_de_la_lista_y_rechaza_el_resto() -> None:
    assert is_allowed("🍾")
    assert is_allowed("🥴")
    # El vaso de chupito NO está entre las reacciones permitidas por Telegram, por mucho
    # que el bot se llame ChupitoBot. Ver §3.2 del spec.
    assert not is_allowed("🥃")
    assert not is_allowed("no soy un emoji")


def test_caben_en_un_solo_teclado_inline() -> None:
    from telegram.constants import InlineKeyboardMarkupLimit

    assert len(ALLOWED_EMOJI) + 1 <= InlineKeyboardMarkupLimit.TOTAL_BUTTON_NUMBER
