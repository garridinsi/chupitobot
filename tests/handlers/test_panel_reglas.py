from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import CallbackQuery, Chat, Message, ReactionTypeCustomEmoji, Update, User

from chupitobot.config import Settings
from chupitobot.container import Services
from chupitobot.emoji import ALLOWED_EMOJI
from chupitobot.handlers.panel.rules import on_callback_reglas, on_private_text
from chupitobot.matching.cooldown import CooldownTracker
from chupitobot.services.admins import AdminService
from chupitobot.services.counters import CounterService
from chupitobot.services.rules import RuleService

from .conftest import CHAT, AplicacionFalsa, BotFalso, ContextoFalso

USUARIO = User(id=7, first_name="Quien Sea", is_bot=False, language_code="es")


class BotDePanel(BotFalso):
    """Amplía el bot falso compartido sin tocarlo: otro agente lo está editando.

    Añade lo que este flujo necesita y el bot falso común no ofrece: `get_chat` (para
    `emojis_permitidos_en`) y `answer_callback_query` (porque los `CallbackQuery` que se
    construyen a mano en este módulo no llegan con un `Bot` real asociado).
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # None o lista vacía = "todas las estándar" (así es como PTB representa el caso normal
        # en el que Telegram omite el campo). Para simular una restricción real, hay que dar
        # una lista NO vacía cuyo contenido no deje ningún emoji utilizable tras filtrar
        # (p. ej. solo `ReactionTypeCustomEmoji`, que no tiene atributo `.emoji`).
        self.reacciones_disponibles: list[Any] | None = None

    async def get_chat(self, chat_id: int) -> Any:
        return type("C", (), {"available_reactions": self.reacciones_disponibles})()

    async def answer_callback_query(self, callback_query_id: str, **kwargs: Any) -> bool:
        return True


@pytest.fixture
async def servicios(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[Services, BotFalso]:
    bot = BotDePanel()
    reglas = RuleService(session_factory)
    await reglas.ensure_group(CHAT, "Los del chupito")
    servicios = Services(
        settings=Settings(bot_token="x:y", _env_file=None),
        rules=reglas,
        counters=CounterService(session_factory),
        admins=AdminService(session_factory, bot),  # type: ignore[arg-type]
        cooldowns=CooldownTracker(),
    )
    return servicios, bot


@pytest.fixture
def contexto(servicios: tuple[Services, BotFalso]) -> ContextoFalso:
    servicio, bot = servicios
    return ContextoFalso(bot=bot, application=AplicacionFalsa(servicio))


def update_callback(data: str, bot: Any) -> Update:
    """`bot` asocia el `Bot` (real en producción, falso aquí) al `CallbackQuery`.

    En producción PTB lo hace solo al deserializar el `Update` que llega de la API; aquí lo
    construimos a mano, así que `consulta.answer()` no tendría de dónde tirar sin esto. Es una
    conveniencia de test, no algo que deba vivir en el handler.
    """
    mensaje = Message(
        message_id=1, date=datetime.now(UTC),
        chat=Chat(id=7, type=Chat.PRIVATE), from_user=USUARIO, text="x",
    )
    consulta = CallbackQuery(
        id="1", from_user=USUARIO, chat_instance="ci", data=data, message=mensaje
    )
    consulta.set_bot(bot)
    return Update(update_id=1, callback_query=consulta)


def update_texto_privado(texto: str) -> Update:
    mensaje = Message(
        message_id=1, date=datetime.now(UTC),
        chat=Chat(id=7, type=Chat.PRIVATE), from_user=USUARIO, text=texto,
    )
    return Update(update_id=1, message=mensaje)


async def test_anadir_una_palabra_de_principio_a_fin(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {}

    await on_callback_reglas(update_callback(f"add:{CHAT}", contexto.bot), cast(Any, contexto))
    assert contexto.user_data["esperando"] == ("palabra", CHAT)

    await on_private_text(update_texto_privado("Cerveza"), cast(Any, contexto))
    assert contexto.user_data["emoji_pendiente"] == (CHAT, "Cerveza")

    indice = ALLOWED_EMOJI.index("🍾")
    await on_callback_reglas(update_callback(f"em:{indice}", contexto.bot), cast(Any, contexto))

    reglas = await servicio.rules.list_rules(CHAT)
    assert [(r.phrase, r.emoji) for r in reglas] == [("Cerveza", "🍾")]
    assert "esperando" not in contexto.user_data


async def test_una_palabra_con_acento_grave_llega_escapada_al_pedir_emoji(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Regresión de la revisión final, hallazgo §2: la palabra viaja entre acentos graves en
    el mensaje, lo que protege de `_` y `*` pero no de un acento grave suelto dentro de la
    propia palabra, que cerraba el bloque de código antes de tiempo.
    """
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {"esperando": ("palabra", CHAT)}
    # Un acento grave al final sobrevive a `validar_frase`: normaliza a "cerveza" (una sola
    # palabra, sin espacio), pero el texto crudo que se guarda y se muestra conserva el
    # acento grave.
    await on_private_text(update_texto_privado("cerveza`"), cast(Any, contexto))
    assert contexto.user_data["emoji_pendiente"] == (CHAT, "cerveza`")
    bot = cast(BotFalso, contexto.bot)
    texto = bot.enviados[-1][1]
    assert "cerveza\\`" in texto
    assert bot.parse_modes[-1] == "Markdown"


async def test_una_frase_de_varias_palabras_se_rechaza_con_un_mensaje_util(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {"esperando": ("palabra", CHAT)}
    await on_private_text(update_texto_privado("me voy a la cama"), cast(Any, contexto))
    assert "palabra" in bot.enviados[-1][1].lower()
    assert await servicio.rules.list_rules(CHAT) == []


async def test_una_palabra_duplicada_se_rechaza(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {"emoji_pendiente": (CHAT, "CERVEZA")}
    indice = ALLOWED_EMOJI.index("🥴")
    await on_callback_reglas(update_callback(f"em:{indice}", contexto.bot), cast(Any, contexto))
    assert len(await servicio.rules.list_rules(CHAT)) == 1


async def test_borrar_una_regla(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {}
    await on_callback_reglas(update_callback(f"del:{regla.id}", contexto.bot), cast(Any, contexto))
    assert await servicio.rules.list_rules(CHAT) == []


async def test_reordenar_una_regla(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    a = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    b = await servicio.rules.add_rule(CHAT, "chupito", "🥴")
    contexto.user_data = {}
    await on_callback_reglas(update_callback(f"up:{b.id}", contexto.bot), cast(Any, contexto))
    assert [r.id for r in await servicio.rules.list_rules(CHAT)] == [b.id, a.id]


async def test_quien_ya_no_es_admin_no_puede_escribir(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.status_miembro = "member"
    contexto.user_data = {}
    await on_callback_reglas(update_callback(f"del:{regla.id}", contexto.bot), cast(Any, contexto))
    assert len(await servicio.rules.list_rules(CHAT)) == 1


async def test_texto_privado_sin_estado_no_hace_nada(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    contexto.user_data = {}
    antes = len(bot.enviados)
    await on_private_text(update_texto_privado("hola"), cast(Any, contexto))
    assert len(bot.enviados) == antes


async def test_cambiar_el_emoji_de_una_regla_existente(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {}

    await on_callback_reglas(
        update_callback(f"edem:{regla.id}", contexto.bot), cast(Any, contexto)
    )
    indice = ALLOWED_EMOJI.index("🥴")
    await on_callback_reglas(
        update_callback(f"sem:{regla.id}:{indice}", contexto.bot), cast(Any, contexto)
    )

    reglas = await servicio.rules.list_rules(CHAT)
    assert [(r.phrase, r.emoji) for r in reglas] == [("cerveza", "🥴")]


async def test_quien_ya_no_es_admin_no_puede_cambiar_el_emoji(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.status_miembro = "member"
    contexto.user_data = {}

    indice = ALLOWED_EMOJI.index("🥴")
    await on_callback_reglas(
        update_callback(f"sem:{regla.id}:{indice}", contexto.bot), cast(Any, contexto)
    )

    reglas = await servicio.rules.list_rules(CHAT)
    assert [(r.phrase, r.emoji) for r in reglas] == [("cerveza", "🍾")]


async def test_cancelar_limpia_esperando_y_emoji_pendiente(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    contexto.user_data = {"esperando": ("palabra", CHAT), "emoji_pendiente": (CHAT, "cerveza")}
    await on_callback_reglas(update_callback("cancel", contexto.bot), cast(Any, contexto))
    assert "esperando" not in contexto.user_data
    assert "emoji_pendiente" not in contexto.user_data


async def test_un_grupo_con_las_reacciones_desactivadas_no_ofrece_teclado(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    cast(BotDePanel, bot).reacciones_disponibles = [ReactionTypeCustomEmoji(custom_emoji_id="123")]
    contexto.user_data = {"esperando": ("palabra", CHAT)}

    await on_private_text(update_texto_privado("cerveza"), cast(Any, contexto))

    assert "restring" in bot.enviados[-1][1].lower()
    assert "emoji_pendiente" not in contexto.user_data
    assert await servicio.rules.list_rules(CHAT) == []


async def test_quien_deja_de_ser_admin_a_mitad_del_alta_no_deja_estado_pegado(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {"emoji_pendiente": (CHAT, "cerveza")}
    bot.status_miembro = "member"

    indice = ALLOWED_EMOJI.index("🍾")
    await on_callback_reglas(update_callback(f"em:{indice}", contexto.bot), cast(Any, contexto))

    assert "emoji_pendiente" not in contexto.user_data
    assert await servicio.rules.list_rules(CHAT) == []


async def test_una_palabra_demasiado_larga_se_rechaza_al_escribirla(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {"esperando": ("palabra", CHAT)}

    await on_private_text(update_texto_privado("a" * 65), cast(Any, contexto))

    assert "palabra" in bot.enviados[-1][1].lower()
    assert "emoji_pendiente" not in contexto.user_data
    assert await servicio.rules.list_rules(CHAT) == []


async def test_indice_de_emoji_fuera_de_rango_no_deja_estado_pegado(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """El bug de la ronda 2: la guarda de rango abría una salida que se saltaba la limpieza."""
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {"emoji_pendiente": (CHAT, "cerveza")}

    await on_callback_reglas(update_callback("em:9999", contexto.bot), cast(Any, contexto))

    assert "emoji_pendiente" not in contexto.user_data
    assert await servicio.rules.list_rules(CHAT) == []


async def test_indice_de_emoji_no_numerico_no_revienta_ni_toca_el_estado(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    pendiente = {"emoji_pendiente": (CHAT, "cerveza")}
    contexto.user_data = dict(pendiente)

    await on_callback_reglas(update_callback("em:abc", contexto.bot), cast(Any, contexto))

    # Nunca llegó a un `rule_id`/índice válido: el estado pendiente queda tal cual estaba,
    # listo para que la persona pulse un botón de verdad.
    assert contexto.user_data == pendiente
    assert await servicio.rules.list_rules(CHAT) == []


async def test_sem_con_partes_incompletas_no_revienta_ni_cambia_nada(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {}

    await on_callback_reglas(update_callback(f"sem:{regla.id}", contexto.bot), cast(Any, contexto))

    reglas = await servicio.rules.list_rules(CHAT)
    assert [(r.phrase, r.emoji) for r in reglas] == [("cerveza", "🍾")]
    assert contexto.user_data == {}


async def test_sem_con_partes_no_numericas_no_revienta_ni_cambia_nada(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {}

    await on_callback_reglas(update_callback("sem:x:y", contexto.bot), cast(Any, contexto))

    reglas = await servicio.rules.list_rules(CHAT)
    assert [(r.phrase, r.emoji) for r in reglas] == [("cerveza", "🍾")]
    assert contexto.user_data == {}


async def test_cambiar_emoji_de_una_regla_con_reacciones_desactivadas_lo_dice(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    cast(BotDePanel, bot).reacciones_disponibles = [ReactionTypeCustomEmoji(custom_emoji_id="123")]
    contexto.user_data = {}

    await on_callback_reglas(
        update_callback(f"edem:{regla.id}", contexto.bot), cast(Any, contexto)
    )

    assert "restring" in bot.enviados[-1][1].lower()
    reglas = await servicio.rules.list_rules(CHAT)
    assert [(r.phrase, r.emoji) for r in reglas] == [("cerveza", "🍾")]
