import logging
from types import SimpleNamespace

import pytest
from telegram import Chat, Message, Update, User
from telegram.error import BadRequest

from chupitobot.config import Settings
from chupitobot.logging_safety import (
    NoChatContentFilter,
    configure_logging,
    error_handler,
)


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


async def test_una_excepcion_de_telegram_si_registra_su_mensaje(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Las excepciones de Telegram son seguras de registrar: fueron redactadas por la API."""
    context = SimpleNamespace(error=BadRequest("Reaction is not allowed in the chat"))
    with caplog.at_level(logging.ERROR):
        await error_handler(None, context)
    assert "Reaction is not allowed" in caplog.text


async def test_una_excepcion_propia_no_registra_su_mensaje(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Las excepciones propias pueden llevar contenido de usuario; no se registra su mensaje."""
    try:
        raise ValueError("Contenido secreto SECRETO123 en la excepción")
    except ValueError as e:
        context = SimpleNamespace(error=e)
        with caplog.at_level(logging.ERROR):
            await error_handler(None, context)
    assert "SECRETO123" not in caplog.text
    assert "ValueError" in caplog.text


def test_configure_logging_pone_el_filtro_en_todos_los_handlers_del_root() -> None:
    """Todos los handlers del root logger llevan el filtro después de configure_logging."""
    configure_logging(Settings(bot_token="x:y", _env_file=None))
    root_handlers = logging.getLogger().handlers
    for handler in root_handlers:
        filters = handler.filters
        assert any(isinstance(f, NoChatContentFilter) for f in filters), (
            f"Handler {handler} no tiene NoChatContentFilter"
        )
