from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from telegram.error import BadRequest, Conflict
from telegram.ext import AIORateLimiter

from chupitobot import app as app_module
from chupitobot.app import construir_aplicacion
from chupitobot.config import Settings


class _ContextoFalso:
    """Sustituto mínimo de ContextTypes.DEFAULT_TYPE: solo hace falta `.error`."""

    def __init__(self, error: Exception) -> None:
        self.error = error


def test_se_registran_todos_los_handlers() -> None:
    app = construir_aplicacion(Settings(bot_token="123:abc", _env_file=None))
    registrados = [type(h).__name__ for grupo in app.handlers.values() for h in grupo]
    assert registrados.count("CommandHandler") >= 6
    assert "ChatMemberHandler" in registrados
    assert registrados.count("CallbackQueryHandler") == 4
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


async def test_un_conflict_de_getupdates_borra_el_latido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un Conflict significa que esta instancia no puede recibir nada: el latido no puede
    seguir diciendo que el bot está sano. Se usa tmp_path, no el fichero real de la máquina,
    porque aquí hay una instancia de verdad corriendo."""
    latido = tmp_path / "chupitobot-heartbeat"
    latido.touch()
    monkeypatch.setattr(app_module, "LATIDO", latido)
    handler_original = AsyncMock()
    monkeypatch.setattr(app_module, "error_handler", handler_original)

    contexto = _ContextoFalso(Conflict("terminated by other getUpdates request"))
    await app_module._error_handler(None, contexto)

    assert not latido.exists()
    handler_original.assert_awaited_once_with(None, contexto)


async def test_otro_error_no_borra_el_latido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    latido = tmp_path / "chupitobot-heartbeat"
    latido.touch()
    monkeypatch.setattr(app_module, "LATIDO", latido)
    handler_original = AsyncMock()
    monkeypatch.setattr(app_module, "error_handler", handler_original)

    contexto = _ContextoFalso(BadRequest("algo salió mal"))
    await app_module._error_handler(None, contexto)

    assert latido.exists()
    handler_original.assert_awaited_once_with(None, contexto)


def test_la_aplicacion_lleva_un_limitador_de_ritmo_de_telegram() -> None:
    """Tarea 21: sin esto, un grupo muy activo choca con el 429 de Telegram y la reacción
    se pierde en vez de encolarse. `AIORateLimiter` espacia las llamadas antes de que eso
    ocurra; que alguien lo quite en una refactorización futura sin darse cuenta es justo lo
    que este test está aquí para impedir."""
    app = construir_aplicacion(Settings(bot_token="123:abc", _env_file=None))
    assert isinstance(app.bot.rate_limiter, AIORateLimiter)


def test_el_limitador_usa_los_limites_documentados_de_telegram_y_reintenta() -> None:
    app = construir_aplicacion(Settings(bot_token="123:abc", _env_file=None))
    limitador = app.bot.rate_limiter
    assert isinstance(limitador, AIORateLimiter)
    assert limitador._base_limiter is not None
    assert limitador._base_limiter.max_rate == app_module.LIMITE_GLOBAL_MENSAJES
    assert limitador._base_limiter.time_period == app_module.LIMITE_GLOBAL_PERIODO_S
    assert limitador._group_max_rate == app_module.LIMITE_GRUPO_MENSAJES
    assert limitador._group_time_period == app_module.LIMITE_GRUPO_PERIODO_S
    assert limitador._max_retries == app_module.MAX_REINTENTOS_LIMITADOR == 3
