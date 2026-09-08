"""El marcador, bajo demanda.

No hay mensaje fijado que se auto-edite: con 20 mensajes por minuto de tope en un grupo, un
marcador que se re-edita en cada acierto es un generador de errores 429. Ver spec §7.4.

`/marcador` también funciona por privado (ver `cmd_marcador` y `on_callback_marcador`): en
lugar de un grupo fijo, la persona elige de una lista de botones a qué grupo, de los que es
miembro AHORA MISMO, quiere ver el marcador. Telegram no permite preguntar "en qué grupos
está esta persona", solo al revés (`getChatMember`), así que la lista sale de recorrer los
grupos que el bot conoce y comprobar la pertenencia uno por uno (`AdminService.is_member`,
que comparte caché con `is_admin` -- ver services/admins.py).

Regla de privacidad (la que más importa de este módulo): nadie puede ver en privado nada que
no pudiera ver ya escribiendo /marcador en el grupo. Por eso `_enviar_marcador` es la MISMA
función para el grupo y para la vista privada de un grupo elegido, con una única adición
exclusiva de privado: la propia línea de "cuántas veces has dicho tú cada palabra", que es
dato de quien pregunta y por eso se muestra tanto si el ranking está activado como si no (a
diferencia del top de personas, que si no está activado, no se enseña ni en grupo ni en
privado). No amplía la audiencia, solo cambia el sitio donde se lee.
"""

from __future__ import annotations

import contextlib
import logging

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import ContextTypes
from telegram.helpers import escape_markdown

from chupitobot.container import services
from chupitobot.db.models import Rule, UserHit
from chupitobot.i18n import resolve_language, t
from chupitobot.services.rules import GroupConfig

logger = logging.getLogger(__name__)

MAXIMO_PALABRAS = 20
MAXIMO_PERSONAS = 10

CB_MARCADOR = "mrc:"


async def cmd_marcador(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    quien = update.effective_user
    if chat is None:
        return

    if chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        svc = services(context)
        config = svc.rules.get(chat.id)
        idioma = config.language if config is not None else "es"
        await _enviar_marcador(context, envia_a=chat.id, chat_id=chat.id, idioma=idioma,
                                config=config)
        return

    if chat.type == ChatType.PRIVATE and quien is not None:
        idioma = resolve_language(quien.language_code)
        await _listar_grupos_de_quien_pregunta(context, quien.id, idioma)


async def _listar_grupos_de_quien_pregunta(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, idioma: str
) -> None:
    svc = services(context)
    # fresh=False (dentro de groups_member_of): un dato de hasta cache_ttl_s es aceptable
    # para pintar la lista de botones, y evita una consulta a Telegram por grupo en cada
    # pulsación. La comprobación que de verdad importa, `is_member(fresh=True)`, se repite
    # al elegir un grupo concreto -- ver `on_callback_marcador`.
    grupos = await svc.admins.groups_member_of(user_id)
    if not grupos:
        await context.bot.send_message(
            chat_id=user_id, text=t("privado.marcador_sin_grupos", idioma)
        )
        return

    filas = [
        [InlineKeyboardButton(
            grupo.title or str(grupo.chat_id), callback_data=f"{CB_MARCADOR}{grupo.chat_id}"
        )]
        for grupo in grupos
    ]
    await context.bot.send_message(
        chat_id=user_id,
        text=t("privado.marcador_elige_grupo", idioma),
        reply_markup=InlineKeyboardMarkup(filas),
    )


async def on_callback_marcador(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    consulta = update.callback_query
    quien = update.effective_user
    if consulta is None or quien is None or consulta.data is None:
        return
    with contextlib.suppress(TelegramError):
        await consulta.answer()

    idioma = resolve_language(quien.language_code)
    if not consulta.data.startswith(CB_MARCADOR):
        return
    try:
        chat_id = int(consulta.data[len(CB_MARCADOR):])
    except ValueError:
        return

    svc = services(context)
    # fresh=True: este es el momento de enseñar de verdad los datos del grupo, no solo de
    # pintar un botón. Ante la duda (Telegram falla, o ya no es miembro) no se enseña.
    if not await svc.admins.is_member(chat_id, quien.id):
        await context.bot.send_message(
            chat_id=quien.id, text=t("privado.marcador_sin_grupos", idioma)
        )
        return

    config = svc.rules.get(chat_id)
    await _enviar_marcador(
        context, envia_a=quien.id, chat_id=chat_id, idioma=idioma, config=config,
        user_id=quien.id,
    )


async def _enviar_marcador(
    context: ContextTypes.DEFAULT_TYPE, *, envia_a: int, chat_id: int, idioma: str,
    config: GroupConfig | None, user_id: int | None = None,
) -> None:
    """Construye y envía el marcador de `chat_id` a `envia_a`.

    `envia_a` y `chat_id` son el mismo valor cuando se pide desde el grupo, y distintos
    cuando se pide desde privado (se envía al chat de la persona, con los datos del grupo
    elegido). `user_id`, si se da, añade la línea del recuento propio de esa persona: solo
    ocurre en privado, nunca en el grupo (ver docstring del módulo).
    """
    svc = services(context)

    # Sin esto el marcador enseñaría el estado de hace un volcado.
    await svc.counters.flush()

    palabras = [
        fila for fila in await svc.counters.top_rules(chat_id, MAXIMO_PALABRAS) if fila[2] > 0
    ]
    if not palabras:
        await context.bot.send_message(chat_id=envia_a, text=t("grupo.marcador_vacio", idioma))
        return

    lineas = [t("grupo.marcador_titulo", idioma), ""]
    # Igual que el listado del panel: la palabra la escribe el admin y se guarda cruda, así
    # que un acento grave al final sobrevive a `validar_frase` y rompía /marcador entero sin
    # este escapado (revisión final §2, ronda 2).
    lineas += [
        t("grupo.marcador_linea", idioma, emoji=emoji, palabra=escape_markdown(palabra),
          cuenta=cuenta)
        for palabra, emoji, cuenta in palabras
    ]

    if config is not None and config.ranking_enabled:
        personas = await svc.counters.top_users(chat_id, MAXIMO_PERSONAS)
        if personas:
            lineas.append(t("grupo.marcador_personas", idioma))
            for posicion, (uid, total) in enumerate(personas, start=1):
                # El nombre de pantalla lo elige cada miembro, nadie lo controla: sin
                # escapar, un `_` suelto rompe /marcador para todo el grupo (revisión
                # final, hallazgo §2).
                nombre = escape_markdown(await _nombre(context, chat_id, uid))
                lineas.append(
                    t("grupo.marcador_persona_linea", idioma,
                      posicion=posicion, nombre=nombre, cuenta=total)
                )

    if user_id is not None:
        mias = await _mi_recuento(svc.counters.session_factory, chat_id, user_id)
        if mias:
            lineas.append(t("privado.mi_recuento_titulo", idioma))
            lineas += [
                t("privado.mi_recuento_linea", idioma, palabra=escape_markdown(palabra),
                  cuenta=cuenta)
                for palabra, _emoji, cuenta in mias
            ]

    await context.bot.send_message(
        chat_id=envia_a, text="\n".join(lineas), parse_mode="Markdown"
    )


async def _mi_recuento(
    session_factory: async_sessionmaker[AsyncSession], chat_id: int, user_id: int
) -> list[tuple[str, str, int]]:
    """El recuento de quien pregunta, palabra por palabra. Sale de `user_hits` sin mirar si
    el grupo tiene el ranking activado: es dato suyo, no del grupo, así que se muestra igual
    en los dos casos. Si no hay ninguna fila (el grupo nunca tuvo el ranking activado, o esta
    persona nunca disparó ninguna regla), la lista sale vacía y no se añade nada.
    """
    async with session_factory() as session:
        filas = await session.execute(
            select(Rule.phrase, Rule.emoji, UserHit.count)
            .join(Rule, Rule.id == UserHit.rule_id)
            .where(UserHit.chat_id == chat_id, UserHit.user_id == user_id)
            .order_by(desc(UserHit.count))
        )
        return [(p, e, c) for p, e, c in filas.all()]


async def _nombre(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int) -> str:
    """El nombre se pide a Telegram en el momento; nunca se guarda en la base de datos."""
    try:
        miembro = await context.bot.get_chat_member(chat_id=chat_id, user_id=user_id)
        return miembro.user.full_name
    except TelegramError:
        return str(user_id)
