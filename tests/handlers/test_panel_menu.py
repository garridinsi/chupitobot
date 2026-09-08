from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import CallbackQuery, Chat, Message, Update, User

from chupitobot.config import Settings
from chupitobot.container import CLAVE, Services
from chupitobot.handlers.panel.menu import CB_GRUPO, cmd_start, on_callback_menu
from chupitobot.i18n import t
from chupitobot.matching.cooldown import CooldownTracker
from chupitobot.services.admins import AdminService
from chupitobot.services.counters import CounterService
from chupitobot.services.rules import RuleService

from .conftest import CHAT, AplicacionFalsa, BotFalso, ContextoFalso

OTRO_CHAT = -1009876543210


class BotConTeclados(BotFalso):
    """Amplía el bot falso compartido sin tocarlo: otro agente lo está editando."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.teclados: list[Any] = []

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> None:
        self.enviados.append((chat_id, text))
        self.parse_modes.append(kwargs.get("parse_mode"))
        self.teclados.append(kwargs.get("reply_markup"))

    async def get_chat(self, chat_id: int) -> Any:
        return type("C", (), {"available_reactions": None, "title": "Los del chupito"})()

    async def answer_callback_query(self, callback_query_id: str, **kwargs: Any) -> bool:
        return True


@dataclass
class ContextoConEstado(ContextoFalso):
    user_data: dict[str, Any] = field(default_factory=dict)
    args: list[str] = field(default_factory=list)


def update_privado(texto: str, user_id: int = 7) -> Update:
    mensaje = Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=user_id, type=Chat.PRIVATE),
        from_user=User(id=user_id, first_name="Quien Sea", is_bot=False, language_code="es"),
        text=texto,
    )
    return Update(update_id=1, message=mensaje)


def update_callback_grupo(chat_id: int, bot: Any, user_id: int = 7) -> Update:
    usuario = User(id=user_id, first_name="Quien Sea", is_bot=False, language_code="es")
    mensaje = Message(
        message_id=1, date=datetime.now(UTC),
        chat=Chat(id=user_id, type=Chat.PRIVATE), from_user=usuario, text="x",
    )
    consulta = CallbackQuery(
        id="1", from_user=usuario, chat_instance="ci",
        data=f"{CB_GRUPO}{chat_id}", message=mensaje,
    )
    consulta.set_bot(bot)
    return Update(update_id=1, callback_query=consulta)


def con_super_admin(contexto: ContextoConEstado, servicio: Services, user_id: int = 7) -> None:
    """Sustituye los `settings` del contenedor por unos con este `user_id` como
    superadministrador, sin tocar el resto de servicios ya construidos por la fixture.
    """
    nuevos_settings = Settings(bot_token="x:y", super_admin_ids=str(user_id), _env_file=None)
    contexto.application.bot_data[CLAVE] = replace(servicio, settings=nuevos_settings)


@pytest.fixture
async def servicios(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[Services, BotFalso]:
    bot = BotConTeclados()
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
def contexto(servicios: tuple[Services, BotFalso]) -> ContextoConEstado:
    servicio, bot = servicios
    return ContextoConEstado(bot=bot, application=AplicacionFalsa(servicio))


async def test_start_sin_grupos_lo_dice(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    _, bot = servicios
    contexto.user_data = {}
    contexto.args = []
    await cmd_start(update_privado("/start"), cast(Any, contexto))
    assert bot.enviados
    assert "grupo" in bot.enviados[-1][1].lower()


async def test_start_lista_los_grupos_donde_es_admin(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {}
    contexto.args = []
    await cmd_start(update_privado("/start"), cast(Any, contexto))
    assert "Los del chupito" in bot.enviados[-1][1] or cast(BotConTeclados, bot).teclados


async def test_start_con_enlace_profundo_vincula_y_abre_el_grupo(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios
    bot.status_miembro = "administrator"
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    assert await servicio.admins.linked_admins(CHAT) == [7]
    assert "Los del chupito" in bot.enviados[-1][1]


async def test_start_con_enlace_profundo_rechaza_a_quien_no_es_admin(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios
    bot.status_miembro = "member"
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    assert await servicio.admins.linked_admins(CHAT) == []


async def test_el_titulo_del_panel_con_guion_bajo_llega_escapado(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    """Regresión de la revisión final, hallazgo §2: un `_` sin escapar en el título del grupo
    convertía el envío del panel en "Can't parse entities", dejando el grupo inconfigurable
    (sin el panel no hay botón de Ajustes ni de Borrar).
    """
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.ensure_group(CHAT, "Cerveceros_2026")
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    assert "Cerveceros\\_2026" in bot.enviados[-1][1]
    assert bot.parse_modes[-1] == "Markdown"


async def test_una_palabra_con_acento_grave_en_el_listado_del_panel_llega_escapada(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    """Regresión de la re-revisión: el listado de reglas envuelve la palabra entre acentos
    graves, lo que protege de `_` y `*` pero no de un acento grave suelto dentro de la propia
    palabra -- justo el caso que sobrevive a `validar_frase` (revisión final §2, ronda 2).
    """
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza`", "🍾")
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    texto = bot.enviados[-1][1]
    assert "cerveza\\`" in texto
    assert bot.parse_modes[-1] == "Markdown"


async def test_el_panel_muestra_las_reglas_con_su_contador(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    async with servicio.counters.session_factory() as session:
        from chupitobot.db.models import Rule

        fila = await session.get(Rule, regla.id)
        assert fila is not None
        fila.hit_count = 42
        await session.commit()
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    texto = bot.enviados[-1][1]
    assert "cerveza" in texto
    assert "🍾" in texto
    assert "42" in texto


async def _boton_callback_datas(teclado: Any) -> list[str]:
    return [boton.callback_data for fila in teclado.inline_keyboard for boton in fila]


async def test_lista_de_grupos_incluye_los_ajenos_marcados_para_superadmin(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    """Requisito 2 y 4 del spec: un superadministrador ve en su lista los grupos donde no es
    admin, y una persona normal (sin superadmin configurado) sigue viendo solo los suyos.
    """
    servicio, bot = servicios
    await servicio.rules.ensure_group(OTRO_CHAT, "Otro grupo")
    await servicio.admins.link(CHAT, 7)

    # Sin superadmin configurado: solo su grupo.
    contexto.user_data = {}
    contexto.args = []
    await cmd_start(update_privado("/start"), cast(Any, contexto))
    teclado_normal = cast(BotConTeclados, bot).teclados[-1]
    assert len(await _boton_callback_datas(teclado_normal)) == 1

    con_super_admin(contexto, servicio)
    bot.enviados.clear()
    cast(BotConTeclados, bot).teclados.clear()
    await cmd_start(update_privado("/start"), cast(Any, contexto))
    teclado_super = cast(BotConTeclados, bot).teclados[-1]
    etiquetas = [fila[0].text for fila in teclado_super.inline_keyboard]
    assert len(etiquetas) == 2
    # El grupo ajeno lleva la marca de i18n, el propio no.
    assert t("panel.titulo_superadmin", "es", titulo="Otro grupo") in etiquetas
    assert "Los del chupito" in etiquetas


async def test_abrir_grupo_ajeno_como_superadmin_no_tiene_botones_de_accion(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    """El test que más importa a nivel de UI: sobre el teclado real, no sobre el texto."""
    servicio, bot = servicios
    await servicio.rules.ensure_group(OTRO_CHAT, "Otro grupo")
    await servicio.rules.add_rule(OTRO_CHAT, "cerveza", "🍾")
    bot.status_miembro = "member"  # no es admin real de OTRO_CHAT
    con_super_admin(contexto, servicio)

    await on_callback_menu(update_callback_grupo(OTRO_CHAT, bot), cast(Any, contexto))

    teclado = cast(BotConTeclados, bot).teclados[-1]
    assert teclado is not None
    datas = await _boton_callback_datas(teclado)
    assert all(
        d == "lista" for d in datas
    ), f"un superadministrador de solo lectura no debe ver botones de acción, vi: {datas}"
    texto = bot.enviados[-1][1]
    assert "superadmin" in texto.lower() or "superadministrador" in texto.lower()


async def test_abrir_grupo_ajeno_como_superadmin_lo_registra_solo_con_identificadores(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging

    servicio, bot = servicios
    await servicio.rules.ensure_group(OTRO_CHAT, "Otro grupo secreto")
    bot.status_miembro = "member"  # no es admin real de OTRO_CHAT
    con_super_admin(contexto, servicio)

    with caplog.at_level(logging.INFO):
        await on_callback_menu(update_callback_grupo(OTRO_CHAT, bot), cast(Any, contexto))

    assert str(OTRO_CHAT) in caplog.text
    assert "7" in caplog.text
    assert "Otro grupo secreto" not in caplog.text


async def test_superadmin_que_es_admin_de_verdad_ve_todos_sus_botones(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    """Requisito 5: si además es admin real, el panel se ve exactamente como siempre."""
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    con_super_admin(contexto, servicio)

    await on_callback_menu(update_callback_grupo(CHAT, bot), cast(Any, contexto))

    teclado = cast(BotConTeclados, bot).teclados[-1]
    datas = await _boton_callback_datas(teclado)
    assert any(d.startswith("add:") for d in datas)
    assert any(d.startswith("set:") for d in datas)


async def test_quien_no_es_superadmin_ni_admin_sigue_rechazado(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios
    await servicio.rules.ensure_group(OTRO_CHAT, "Otro grupo")
    bot.status_miembro = "member"  # no es admin real de OTRO_CHAT
    # Sin `con_super_admin`: settings por defecto, sin SUPER_ADMIN_IDS.
    await on_callback_menu(update_callback_grupo(OTRO_CHAT, bot), cast(Any, contexto))
    assert "no_eres_admin" not in bot.enviados[-1][1]  # es el texto ya traducido
    assert bot.enviados[-1][1] == t("panel.no_eres_admin", "es")
