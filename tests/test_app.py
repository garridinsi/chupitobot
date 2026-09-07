from chupitobot.app import construir_aplicacion
from chupitobot.config import Settings


def test_se_registran_todos_los_handlers() -> None:
    app = construir_aplicacion(Settings(bot_token="123:abc", _env_file=None))
    registrados = [type(h).__name__ for grupo in app.handlers.values() for h in grupo]
    assert registrados.count("CommandHandler") >= 6
    assert "ChatMemberHandler" in registrados
    assert registrados.count("CallbackQueryHandler") == 3
    assert registrados.count("MessageHandler") == 2


def test_los_mensajes_editados_no_llegan_a_la_ruta_caliente() -> None:
    """D9 del spec: contar las ediciones permitiría inflar el marcador editando un
    mensaje cincuenta veces. El filtro UpdateType.MESSAGE es lo que lo impide."""
    from telegram.ext import MessageHandler, filters

    app = construir_aplicacion(Settings(bot_token="123:abc", _env_file=None))
    de_grupo = [
        h
        for grupo in app.handlers.values()
        for h in grupo
        if isinstance(h, MessageHandler) and "UpdateType.MESSAGE" in repr(h.filters)
    ]
    assert de_grupo, "el handler de grupo no filtra por UpdateType.MESSAGE"
    assert filters.UpdateType.EDITED_MESSAGE.check_update is not None


def test_el_error_handler_esta_puesto() -> None:
    app = construir_aplicacion(Settings(bot_token="123:abc", _env_file=None))
    assert app.error_handlers


def test_los_servicios_estan_en_bot_data() -> None:
    app = construir_aplicacion(Settings(bot_token="123:abc", _env_file=None))
    from chupitobot.container import CLAVE, Services

    assert isinstance(app.bot_data[CLAVE], Services)
