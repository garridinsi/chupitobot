"""La única cosa que impide que el contenido de los chats acabe en disco.

Con el privacy mode desactivado el proceso recibe todos los mensajes de todos los grupos.
La promesa de no persistencia no se sostiene sola: se impone aquí y se prueba en
tests/test_logging_safety.py y tests/handlers/test_group_privacidad.py.

Tres capas:
  1. ruff G004 prohíbe f-strings en llamadas al logger, así que todo lo que se registra
     llega como argumento inspeccionable en lugar de como cadena ya formateada.
  2. NoChatContentFilter rechaza cualquier registro que arrastre un Update o un Message.
  3. error_handler formatea la excepción sin volcar el update, que es la vía más habitual
     por la que texto de chats acaba en un fichero de log.
"""

from __future__ import annotations

import logging
import traceback
from typing import TYPE_CHECKING

from telegram import Message, Update
from telegram.error import TelegramError

if TYPE_CHECKING:
    from telegram.ext import ContextTypes

    from chupitobot.config import Settings

_PROHIBIDO = (Update, Message)

logger = logging.getLogger(__name__)


class NoChatContentFilter(logging.Filter):
    """Descarta registros que contengan objetos con texto de chats."""

    def filter(self, record: logging.LogRecord) -> bool:
        candidatos: list[object] = [record.msg]
        args = record.args
        if isinstance(args, dict):
            candidatos.extend(args.values())
        elif isinstance(args, tuple):
            candidatos.extend(args)
        return not any(isinstance(valor, _PROHIBIDO) for valor in candidatos)


def add_privacy_filter(handler: logging.Handler) -> None:
    """La forma correcta de añadir un handler de logging en este proyecto.

    Los filtros de un logger no se aplican a los registros que le llegan propagados desde
    sus hijos, así que el filtro tiene que vivir en cada handler. Cualquier handler nuevo
    pasa por aquí; lo dice CONTRIBUTING.md y lo comprueba un test.
    """
    handler.addFilter(NoChatContentFilter())


def configure_logging(settings: Settings) -> None:
    """Configura el logging raíz con el filtro puesto en todos los handlers."""
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
    )
    for handler in logging.getLogger().handlers:
        add_privacy_filter(handler)

    # Estas dos librerías registran updates y URLs completas en DEBUG.
    logging.getLogger("telegram").setLevel(logging.WARNING)
    logging.getLogger("telegram.ext").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Registra el fallo sin decir una palabra de lo que contenía el update.

    El texto de la excepción solo se registra si viene de la API de Telegram: esos mensajes
    los redacta Telegram y nunca llevan contenido de usuario. Para cualquier otra excepción
    se registra el tipo y la posición del traceback, porque un `str(excepción)` propio puede
    llevar dentro texto del chat y para entonces ya es una cadena, invisible al filtro.
    """
    error = context.error
    chat_id = getattr(getattr(update, "effective_chat", None), "id", None)

    if isinstance(error, TelegramError):
        logger.error(
            "Excepción de la API (chat_id=%s): %s: %s", chat_id, type(error).__name__, error
        )
        return

    origen = "desconocido"
    if error is not None and error.__traceback__ is not None:
        ultimo = traceback.extract_tb(error.__traceback__)[-1]
        origen = f"{ultimo.filename}:{ultimo.lineno}"
    logger.error(
        "Excepción en el handler (chat_id=%s): %s en %s", chat_id, type(error).__name__, origen
    )
