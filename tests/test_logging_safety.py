import logging

from telegram import Chat, Message, Update, User

from chupitobot.logging_safety import NoChatContentFilter


def _mensaje(texto: str) -> Message:
    return Message(
        message_id=1,
        date=None,  # type: ignore[arg-type]
        chat=Chat(id=-100, type=Chat.SUPERGROUP),
        from_user=User(id=7, first_name="Test", is_bot=False),
        text=texto,
    )


def _registro(msg: str, *args: object) -> logging.LogRecord:
    return logging.LogRecord("chupitobot.test", logging.INFO, __file__, 1, msg, args, None)


def test_rechaza_un_registro_que_arrastra_un_message() -> None:
    filtro = NoChatContentFilter()
    assert filtro.filter(_registro("recibido %s", _mensaje("SECRETO123"))) is False


def test_rechaza_un_registro_que_arrastra_un_update() -> None:
    filtro = NoChatContentFilter()
    update = Update(update_id=1, message=_mensaje("SECRETO123"))
    assert filtro.filter(_registro("update %s", update)) is False


def test_rechaza_el_message_pasado_como_msg() -> None:
    filtro = NoChatContentFilter()
    assert filtro.filter(_registro(_mensaje("SECRETO123"))) is False  # type: ignore[arg-type]


def test_rechaza_un_message_anidado_en_un_dict_de_args() -> None:
    filtro = NoChatContentFilter()
    record = logging.makeLogRecord({
        "name": "chupitobot.test",
        "level": logging.INFO,
        "pathname": __file__,
        "lineno": 1,
        "msg": "x %(m)s",
        "args": {"m": _mensaje("SECRETO123")},
    })
    assert filtro.filter(record) is False


def test_deja_pasar_un_registro_normal() -> None:
    filtro = NoChatContentFilter()
    assert filtro.filter(_registro("regla %s desactivada en el grupo %s", 12, -100)) is True
