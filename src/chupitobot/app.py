"""Cableado y arranque.

El orden de registro importa: los handlers de comandos van antes que el MessageHandler
genérico de grupo, y los patrones de callback no se solapan entre sí.
"""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

from telegram.error import Conflict
from telegram.ext import (
    AIORateLimiter,
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from chupitobot.commands_menu import publicar_comandos
from chupitobot.config import Settings
from chupitobot.container import CLAVE, Services
from chupitobot.db.session import create_engine, create_session_factory
from chupitobot.handlers.commands import cmd_help, cmd_olvidame, cmd_privacy
from chupitobot.handlers.group import on_group_message
from chupitobot.handlers.lifecycle import cmd_config, on_my_chat_member
from chupitobot.handlers.panel.menu import cmd_start, on_callback_menu
from chupitobot.handlers.panel.rules import on_callback_reglas, on_private_text
from chupitobot.handlers.panel.settings import on_callback_ajustes
from chupitobot.handlers.scoreboard import cmd_marcador, on_callback_marcador
from chupitobot.logging_safety import configure_logging, error_handler
from chupitobot.matching.cooldown import CooldownTracker
from chupitobot.services.admins import AdminService
from chupitobot.services.counters import CounterService
from chupitobot.services.retention import purgar_grupos_abandonados
from chupitobot.services.rules import RuleService

logger = logging.getLogger(__name__)

LATIDO = Path("/tmp/chupitobot-heartbeat")  # efímero por diseño
INTERVALO_LATIDO_S = 30

# Límites de ritmo documentados por Telegram (https://core.telegram.org/bots/faq#my-bot-is-hitting-limits):
# ~30 mensajes por segundo en total y 20 mensajes por minuto y grupo. No son una elección
# nuestra, son los que impone la API; de ahí que sean también los valores por defecto de
# AIORateLimiter. Se nombran aquí para que un test pueda comprobar que siguen puestos sin
# repetir los números sueltos en la llamada a ApplicationBuilder.
LIMITE_GLOBAL_MENSAJES = 30
LIMITE_GLOBAL_PERIODO_S = 1
LIMITE_GRUPO_MENSAJES = 20
LIMITE_GRUPO_PERIODO_S = 60
# Con el espaciado ya puesto, un RetryAfter que aun así llegue es un grupo excepcionalmente
# activo, no ruido de fondo: vale la pena reintentar unas pocas veces antes de rendirse.
MAX_REINTENTOS_LIMITADOR = 3


# `edited_message` hay que pedirlo: Telegram no lo envía por defecto con allowed_updates.
UPDATES_PERMITIDOS = ["message", "edited_message", "callback_query", "my_chat_member"]


def construir_aplicacion(settings: Settings) -> Application:  # type: ignore[type-arg]
    engine = create_engine(settings.database_url)
    session_factory = create_session_factory(engine)

    application = (
        ApplicationBuilder()
        .token(settings.bot_token)
        .rate_limiter(
            AIORateLimiter(
                overall_max_rate=LIMITE_GLOBAL_MENSAJES,
                overall_time_period=LIMITE_GLOBAL_PERIODO_S,
                group_max_rate=LIMITE_GRUPO_MENSAJES,
                group_time_period=LIMITE_GRUPO_PERIODO_S,
                max_retries=MAX_REINTENTOS_LIMITADOR,
            )
        )
        .post_init(_al_arrancar)
        .post_shutdown(_al_parar)
        .build()
    )

    application.bot_data[CLAVE] = Services(
        settings=settings,
        rules=RuleService(session_factory),
        counters=CounterService(session_factory),
        admins=AdminService(session_factory, application.bot, settings.admin_cache_ttl_s),
        cooldowns=CooldownTracker(),
    )

    privado = filters.ChatType.PRIVATE
    grupos = filters.ChatType.GROUPS

    application.add_handler(CommandHandler("start", cmd_start, filters=privado))
    application.add_handler(CommandHandler("help", cmd_help))
    application.add_handler(CommandHandler("privacy", cmd_privacy))
    application.add_handler(CommandHandler("config", cmd_config, filters=grupos))
    application.add_handler(
        CommandHandler("marcador", cmd_marcador, filters=grupos | privado)
    )
    application.add_handler(CommandHandler("olvidame", cmd_olvidame, filters=grupos))

    application.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))

    application.add_handler(CallbackQueryHandler(on_callback_menu, pattern=r"^(grp:|lista$)"))
    application.add_handler(
        CallbackQueryHandler(
            on_callback_reglas, pattern=r"^(add:|del:|up:|dn:|edem:|em:|sem:|cancel$)"
        )
    )
    application.add_handler(
        CallbackQueryHandler(on_callback_ajustes, pattern=r"^(set:|cd:|lang:|rank:|wipe:)")
    )
    application.add_handler(CallbackQueryHandler(on_callback_marcador, pattern=r"^mrc:"))

    application.add_handler(
        MessageHandler(privado & filters.TEXT & ~filters.COMMAND, on_private_text)
    )
    application.add_handler(
        MessageHandler(
            grupos
            & (filters.UpdateType.MESSAGE | filters.UpdateType.EDITED_MESSAGE)  # D9
            & (filters.TEXT | filters.CAPTION)
            & ~filters.COMMAND,
            on_group_message,
        )
    )

    application.add_error_handler(_error_handler)

    cola = application.job_queue
    if cola is not None:
        cola.run_repeating(_volcar_contadores, interval=settings.counter_flush_interval_s, first=5)
        cola.run_repeating(_latido, interval=INTERVALO_LATIDO_S, first=5)
        cola.run_daily(_purgar, time=dt.time(hour=4, minute=0, tzinfo=dt.UTC))

    return application


async def _al_arrancar(application: Application) -> None:  # type: ignore[type-arg]
    servicios: Services = application.bot_data[CLAVE]
    await servicios.rules.preload()
    logger.info("Configuración de grupos cargada en memoria")
    await publicar_comandos(application.bot)


async def _al_parar(application: Application) -> None:  # type: ignore[type-arg]
    servicios: Services = application.bot_data[CLAVE]
    await servicios.counters.flush()
    logger.info("Contadores pendientes volcados antes de parar")


async def _volcar_contadores(context: ContextTypes.DEFAULT_TYPE) -> None:
    servicios: Services = context.application.bot_data[CLAVE]
    await servicios.counters.flush()


async def _latido(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Prueba de vida real: si getMe responde, el bucle de eventos Y la red funcionan.

    Un healthcheck que solo comprueba que el proceso existe no vale nada: un bot colgado
    esperando a un socket muerto sigue teniendo el proceso vivo.

    Lo que esto demuestra y lo que no: que `getMe` responda prueba que el bucle de eventos y
    la red funcionan, no que las actualizaciones de Telegram estén llegando. El caso conocido
    en el que el bot está vivo pero sordo — un `Conflict` de `getUpdates` porque otra
    instancia usa el mismo token — se cubre aparte en `_error_handler`, que borra el latido en
    cuanto lo ve. Otros modos de "vivo pero sordo" que no impliquen un `Conflict` podrían no
    estar cubiertos por ninguno de los dos.
    """
    await context.bot.get_me()
    LATIDO.touch()


async def _error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Envuelve el `error_handler` de `logging_safety` para reaccionar a un `Conflict`.

    Un `Conflict` de `getUpdates` significa que esta instancia no puede recibir
    actualizaciones porque otra instancia con el mismo token ya las está consumiendo. Seguir
    tocando el fichero de latido en ese estado escondería justo el fallo que el healthcheck
    existe para detectar: el proceso vive, pero el bot está sordo. Por eso se borra aquí, sin
    esperar al siguiente ciclo del job de latido, y solo entonces se delega en el
    `error_handler` original para que siga registrando el fallo como ya hacía.
    """
    if isinstance(context.error, Conflict):
        LATIDO.unlink(missing_ok=True)
        logger.error("Conflicto de getUpdates: otra instancia está usando el mismo token")
    await error_handler(update, context)


async def _purgar(context: ContextTypes.DEFAULT_TYPE) -> None:
    servicios: Services = context.application.bot_data[CLAVE]
    await purgar_grupos_abandonados(
        servicios.rules.session_factory, servicios.settings.retention_days
    )


def main() -> None:
    # Los campos obligatorios llegan del entorno en tiempo de ejecución, no de argumentos.
    settings = Settings()  # type: ignore[call-arg]
    configure_logging(settings)
    application = construir_aplicacion(settings)

    if settings.mode == "webhook":
        application.run_webhook(
            listen=settings.webhook_listen,
            port=settings.webhook_port,
            webhook_url=settings.webhook_url,
            secret_token=settings.webhook_secret_token or None,
            allowed_updates=UPDATES_PERMITIDOS,
        )
    else:
        application.run_polling(allowed_updates=UPDATES_PERMITIDOS)


if __name__ == "__main__":
    main()
