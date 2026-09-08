"""Publica el menú de comandos de Telegram, distinto según quién lo ve.

Los ámbitos de Telegram NO se acumulan: `BotCommandScopeAllChatAdministrators` sustituye
por completo a `BotCommandScopeAllGroupChats` para quien sea admin, no se suma a él. Por eso
el ámbito de administradores repite aquí los cuatro comandos comunes del grupo además de
`config`: si solo publicáramos `config`, un admin perdería /marcador, /olvidame, /help y
/privacy de su menú. Esto no es duplicación accidental que alguien deba "limpiar": es un
requisito de cómo resuelve Telegram los ámbitos.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Final

from telegram import (
    BotCommand,
    BotCommandScopeAllChatAdministrators,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
)
from telegram.error import TelegramError

from chupitobot.i18n import IDIOMAS, t

if TYPE_CHECKING:
    from telegram import Bot, BotCommandScope

logger = logging.getLogger(__name__)

# Orden dentro de cada lista: es el orden en que Telegram los muestra en el menú "/".
# Las claves son instancias, no clases: BotCommandScope no admite construirse sin el
# argumento `type`, que ya fija cada subclase concreta.
REPARTO_POR_AMBITO: Final[dict[BotCommandScope, list[str]]] = {
    BotCommandScopeAllPrivateChats(): ["start", "marcador", "help", "privacy"],
    BotCommandScopeAllGroupChats(): ["marcador", "olvidame", "help", "privacy"],
    BotCommandScopeAllChatAdministrators(): [
        "config",
        "marcador",
        "olvidame",
        "help",
        "privacy",
    ],
}


async def publicar_comandos(bot: Bot) -> None:
    """Publica los tres ámbitos en los dos idiomas soportados: 3 x 2 = 6 llamadas.

    Idempotente: se puede invocar en cada arranque sin acumular nada, cada llamada a
    `set_my_commands` sustituye por completo lo que hubiera antes en ese ámbito e idioma.

    Un fallo publicando el menú no debe impedir que el bot arranque: un menú desactualizado
    es un problema menor comparado con un bot que no levanta porque Telegram no respondió.
    Se captura `TelegramError`, se registra el tipo de error (nunca contenido de chats, que
    aquí ni siquiera existe) y se sigue con el resto de ámbitos e idiomas.
    """
    for scope, nombres_comando in REPARTO_POR_AMBITO.items():
        for idioma in IDIOMAS:
            comandos = [
                BotCommand(nombre, t(f"comando.{nombre}", idioma)) for nombre in nombres_comando
            ]
            try:
                await bot.set_my_commands(comandos, scope=scope, language_code=idioma)
            except TelegramError as error:
                logger.error(
                    "No se pudo publicar el menú de comandos (ámbito %s, idioma %s): %s",
                    type(scope).__name__,
                    idioma,
                    type(error).__name__,
                )
