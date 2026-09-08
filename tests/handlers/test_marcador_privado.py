from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import CallbackQuery, Chat, Message, Update, User
from telegram.error import TelegramError

from chupitobot.config import Settings
from chupitobot.container import Services
from chupitobot.handlers.scoreboard import CB_MARCADOR, cmd_marcador, on_callback_marcador
from chupitobot.i18n import t
from chupitobot.matching.cooldown import CooldownTracker
from chupitobot.services.admins import AdminService
from chupitobot.services.counters import CounterService
from chupitobot.services.rules import RuleService

from .conftest import CHAT, AplicacionFalsa, BotFalso, ContextoFalso, hacer_update

OTRO_CHAT = -1009876543210


@dataclass
class BotConTeclado(BotFalso):
    """Amplía el bot falso compartido con lo mínimo para leer los botones enviados: no se
    reutiliza el de otro fichero de test porque cada agente que toca `handlers/` mantiene el
    suyo, y así ninguno rompe al otro.
    """

    teclados: list[Any] = field(default_factory=list)

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> None:
        if chat_id in self.error_al_enviar_a:
            raise self.error_al_enviar_a[chat_id]
        self.enviados.append((chat_id, text))
        self.parse_modes.append(kwargs.get("parse_mode"))
        self.teclados.append(kwargs.get("reply_markup"))

    async def answer_callback_query(self, callback_query_id: str, **kwargs: Any) -> bool:
        return True


@pytest.fixture
async def servicios(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[Services, BotConTeclado]:
    bot = BotConTeclado()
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
def contexto(servicios: tuple[Services, BotConTeclado]) -> ContextoFalso:
    servicio, bot = servicios
    return ContextoFalso(bot=bot, application=AplicacionFalsa(servicio))


def _botones(teclado: Any) -> list[str]:
    return [boton.callback_data for fila in teclado.inline_keyboard for boton in fila]


def update_privado_marcador(user_id: int = 7, language_code: str | None = "es") -> Update:
    return hacer_update(
        "/marcador", chat_id=user_id, user_id=user_id, chat_type=Chat.PRIVATE,
        language_code=language_code,
    )


def update_callback_marcador(
    chat_id: int, bot: Any, user_id: int = 7, language_code: str | None = "es"
) -> Update:
    usuario = User(id=user_id, first_name="Quien Sea", is_bot=False, language_code=language_code)
    mensaje = Message(
        message_id=1, date=datetime.now(UTC),
        chat=Chat(id=user_id, type=Chat.PRIVATE), from_user=usuario, text="x",
    )
    consulta = CallbackQuery(
        id="1", from_user=usuario, chat_instance="ci",
        data=f"{CB_MARCADOR}{chat_id}", message=mensaje,
    )
    consulta.set_bot(bot)
    return Update(update_id=1, callback_query=consulta)


# ---- 1. miembro de dos grupos: los ve los dos ---------------------------------------


async def test_miembro_de_dos_grupos_los_ve_los_dos(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.ensure_group(OTRO_CHAT, "Otro grupo")
    bot.status_por_chat = {CHAT: "member", OTRO_CHAT: "member"}

    await cmd_marcador(update_privado_marcador(), cast(Any, contexto))

    teclado = bot.teclados[-1]
    assert {CHAT, OTRO_CHAT} == {int(d.split(":")[-1]) for d in _botones(teclado)}


# ---- 2. quien se fue de un grupo no lo ve --------------------------------------------


async def test_quien_se_fue_de_un_grupo_no_lo_ve(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.ensure_group(OTRO_CHAT, "Otro grupo")
    bot.status_por_chat = {CHAT: "left", OTRO_CHAT: "member"}

    await cmd_marcador(update_privado_marcador(), cast(Any, contexto))

    teclado = bot.teclados[-1]
    assert {OTRO_CHAT} == {int(d.split(":")[-1]) for d in _botones(teclado)}


# ---- 3. grupo sin ranking: recuento por palabra, sin el top de personas --------------


async def test_grupo_sin_ranking_no_muestra_el_top_de_personas(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    bot.status_por_chat = {CHAT: "member"}
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    servicio.counters.record(CHAT, [regla.id], user_id=7)

    await on_callback_marcador(update_callback_marcador(CHAT, bot), cast(Any, contexto))

    texto = bot.enviados[-1][1]
    assert "cerveza" in texto
    assert t("grupo.marcador_personas", "es").strip() not in texto


# ---- 4. grupo con ranking: sí muestra el top -----------------------------------------


async def test_grupo_con_ranking_muestra_el_top(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    bot.status_por_chat = {CHAT: "member"}
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    servicio.counters.record(CHAT, [regla.id], user_id=7)

    await on_callback_marcador(update_callback_marcador(CHAT, bot), cast(Any, contexto))

    texto = bot.enviados[-1][1]
    assert t("grupo.marcador_personas", "es").strip() in texto


# ---- 5. el recuento propio aparece aunque el grupo no tenga ranking, si hay fila -----


async def test_recuento_propio_aparece_aunque_no_haya_ranking(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    bot.status_por_chat = {CHAT: "member"}
    regla = await servicio.rules.add_rule(CHAT, "Efteling", "🍾")
    # Se graba con user_id aunque el grupo no tenga el ranking activado: lo que importa aquí
    # es si existe la fila en user_hits, no el ajuste actual del grupo (igual que hace
    # `test_sin_ranking_no_muestra_personas` en tests/handlers/test_marcador.py).
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    assert servicio.rules.get(CHAT) is not None
    assert servicio.rules.get(CHAT).ranking_enabled is False  # type: ignore[union-attr]

    await on_callback_marcador(update_callback_marcador(CHAT, bot), cast(Any, contexto))

    texto = bot.enviados[-1][1]
    assert "Efteling" in texto
    assert "4" in texto
    assert t("grupo.marcador_personas", "es").strip() not in texto


async def test_recuento_propio_no_sale_si_no_hay_fila(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    """Sin filas en user_hits para esta persona, no debe aparecer la sección: no hay que
    inventar un cero."""
    servicio, bot = servicios
    bot.status_por_chat = {CHAT: "member"}
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    servicio.counters.record(CHAT, [regla.id])  # sin user_id: nadie queda registrado

    await on_callback_marcador(update_callback_marcador(CHAT, bot), cast(Any, contexto))

    texto = bot.enviados[-1][1]
    assert "Has dicho" not in texto


async def test_recuento_propio_no_mezcla_datos_de_otra_persona(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    """La regla de privacidad es la que más importa: nunca dato de otra persona, ni siquiera
    como "tu recuento" por error."""
    servicio, bot = servicios
    bot.status_por_chat = {CHAT: "member"}
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    servicio.counters.record(CHAT, [regla.id], user_id=99)  # otra persona, no quien pregunta

    await on_callback_marcador(update_callback_marcador(CHAT, bot, user_id=7), cast(Any, contexto))

    texto = bot.enviados[-1][1]
    assert "Has dicho" not in texto


# ---- 6. nadie es miembro de ningún grupo: mensaje claro, sin reventar ----------------


async def test_sin_grupos_lo_dice_claramente(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    bot.status_por_chat = {CHAT: "left"}

    await cmd_marcador(update_privado_marcador(), cast(Any, contexto))

    assert bot.enviados
    assert bot.enviados[-1][1] == t("privado.marcador_sin_grupos", "es")


# ---- 7. si getChatMember falla, ese grupo no se lista --------------------------------


async def test_si_getchatmember_falla_el_grupo_no_se_lista(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.ensure_group(OTRO_CHAT, "Otro grupo")
    bot.status_por_chat = {OTRO_CHAT: "member"}
    bot.error_get_chat_member_en = {CHAT: TelegramError("boom")}

    await cmd_marcador(update_privado_marcador(), cast(Any, contexto))

    teclado = bot.teclados[-1]
    assert {OTRO_CHAT} == {int(d.split(":")[-1]) for d in _botones(teclado)}


# ---- el idioma en privado es el de quien pregunta, no el del grupo -------------------


async def test_en_privado_usa_el_idioma_de_quien_pregunta(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    bot.status_por_chat = {CHAT: "left"}

    await cmd_marcador(update_privado_marcador(language_code="en"), cast(Any, contexto))

    assert bot.enviados[-1][1] == t("privado.marcador_sin_grupos", "en")


# ---- las palabras y el título se escapan igual que en el grupo -----------------------


async def test_una_palabra_con_acento_grave_llega_escapada_en_privado(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    bot.status_por_chat = {CHAT: "member"}
    regla = await servicio.rules.add_rule(CHAT, "cerveza`", "🍾")
    servicio.counters.record(CHAT, [regla.id])

    await on_callback_marcador(update_callback_marcador(CHAT, bot), cast(Any, contexto))

    texto = bot.enviados[-1][1]
    assert "cerveza\\`" in texto
    assert bot.parse_modes[-1] == "Markdown"


async def test_el_titulo_del_grupo_no_se_usa_sin_escapar_en_el_boton(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    """Los botones no llevan Markdown (son texto plano de Telegram), pero si algún día el
    título se interpola en un mensaje aparte, debe pasar por `escape_markdown` igual que en
    el panel. Aquí solo comprobamos que el título aparece tal cual en el botón."""
    servicio, bot = servicios
    await servicio.rules.ensure_group(OTRO_CHAT, "Cerveceros_2026")
    bot.status_por_chat = {CHAT: "member", OTRO_CHAT: "member"}

    await cmd_marcador(update_privado_marcador(), cast(Any, contexto))

    teclado = bot.teclados[-1]
    etiquetas = [boton.text for fila in teclado.inline_keyboard for boton in fila]
    assert "Cerveceros_2026" in etiquetas


# ---- /marcador en el grupo sigue funcionando exactamente igual que antes ------------


async def test_marcador_en_grupo_sigue_funcionando_igual(
    servicios: tuple[Services, BotConTeclado], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    servicio.counters.record(CHAT, [regla.id])

    await cmd_marcador(hacer_update("/marcador"), cast(Any, contexto))

    texto = bot.enviados[-1][1]
    assert "cerveza" in texto
    assert "1" in texto
    # En el grupo nunca debe aparecer la sección de "tu recuento": eso solo existe en
    # privado, la audiencia del grupo sigue siendo exactamente la de antes.
    assert "Has dicho" not in texto
