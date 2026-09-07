from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import CallbackQuery, Chat, InlineKeyboardMarkup, Message, Update, User

from chupitobot.config import Settings
from chupitobot.container import Services
from chupitobot.handlers.panel.settings import on_callback_ajustes
from chupitobot.matching.cooldown import CooldownTracker
from chupitobot.services.admins import AdminService
from chupitobot.services.counters import CounterService
from chupitobot.services.rules import RuleService

from .conftest import CHAT, AplicacionFalsa, BotFalso, ContextoFalso

USUARIO = User(id=7, first_name="Quien Sea", is_bot=False, language_code="es")


@dataclass
class BotConTeclado(BotFalso):
    """Amplía el bot falso compartido con lo mínimo para leer los `callback_data` de los
    botones enviados: hace falta para comprobar que el panel de ajustes lleva a las pantallas
    de confirmación correctas, no solo que el handler sabe reaccionar a ellas si se le llaman
    a mano (revisión final, hallazgo §3).
    """

    teclados: list[InlineKeyboardMarkup | None] = field(default_factory=list)

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> None:
        self.enviados.append((chat_id, text))
        self.parse_modes.append(kwargs.get("parse_mode"))
        self.teclados.append(kwargs.get("reply_markup"))


def _callback_datas(teclado: InlineKeyboardMarkup | None) -> list[str]:
    assert teclado is not None
    return [boton.callback_data for fila in teclado.inline_keyboard for boton in fila]


@pytest.fixture
async def servicios_con_teclado(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[Services, BotConTeclado]:
    """Igual que la fixture `servicios` del conftest común, pero con un bot que sí registra
    `reply_markup`. Solo la usan los tests que necesitan leer los botones del panel.
    """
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
def contexto_con_teclado(
    servicios_con_teclado: tuple[Services, BotConTeclado],
) -> ContextoFalso:
    servicio, bot = servicios_con_teclado
    return ContextoFalso(bot=bot, application=AplicacionFalsa(servicio))


class _BotParaResponderCallback:
    """Solo lo que necesita `CallbackQuery.answer()` para no reventar sin un bot real."""

    async def answer_callback_query(self, *args: Any, **kwargs: Any) -> bool:
        return True


def update_callback(data: str) -> Update:
    """Ayudante propio: no se importa el de `test_panel_reglas.py`, que edita otro agente."""
    mensaje = Message(
        message_id=1, date=datetime.now(UTC),
        chat=Chat(id=7, type=Chat.PRIVATE), from_user=USUARIO, text="x",
    )
    consulta = CallbackQuery(
        id="1", from_user=USUARIO, chat_instance="ci", data=data, message=mensaje
    )
    consulta.set_bot(cast(Any, _BotParaResponderCallback()))
    return Update(update_id=1, callback_query=consulta)


async def test_activar_el_ranking_lo_anuncia_en_el_grupo(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"rank:{CHAT}:1"), cast(Any, contexto))
    config = servicio.rules.get(CHAT)
    assert config is not None and config.ranking_enabled is True
    # El aviso al grupo no es cortesía: es el requisito de transparencia del spec §8.
    assert any(destino == CHAT for destino, _ in bot.enviados)


async def test_desactivar_el_ranking_borra_los_datos_de_personas(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    await servicio.counters.flush()
    assert await servicio.counters.top_users(CHAT) == [(7, 1)]

    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"rank:{CHAT}:0"), cast(Any, contexto))
    assert await servicio.counters.top_users(CHAT) == []


async def test_desactivar_el_ranking_sin_volcar_no_resucita_los_datos(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Regresión del hallazgo crítico: `_por_persona` conservaba lo de los últimos segundos
    y el siguiente volcado reinsertaba filas de un grupo cuyo ranking se acaba de apagar.
    """
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    # Sin flush a propósito: así es como llega en producción, cada 10s como mucho.
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"rank:{CHAT}:0"), cast(Any, contexto))
    await servicio.counters.flush()
    assert await servicio.counters.top_users(CHAT) == []


async def test_el_boton_de_activar_ranking_pide_confirmacion_pero_apagarlo_es_directo(
    servicios_con_teclado: tuple[Services, BotConTeclado], contexto_con_teclado: ContextoFalso
) -> None:
    """La activación del ranking es la única recogida de dato personal opcional del sistema:
    su botón debe llevar a una pantalla de consentimiento, no activar de un toque. Apagarlo
    no recoge nada nuevo, así que ese botón sigue siendo directo (revisión final, §3).
    """
    servicio, bot = servicios_con_teclado
    await servicio.admins.link(CHAT, 7)
    contexto_con_teclado.user_data = {}
    await on_callback_ajustes(update_callback(f"set:{CHAT}"), cast(Any, contexto_con_teclado))
    datas = _callback_datas(bot.teclados[-1])
    assert f"rank:{CHAT}:confirmar" in datas
    assert f"rank:{CHAT}:1" not in datas

    await servicio.rules.set_ranking(CHAT, True)
    await on_callback_ajustes(update_callback(f"set:{CHAT}"), cast(Any, contexto_con_teclado))
    datas = _callback_datas(bot.teclados[-1])
    assert f"rank:{CHAT}:0" in datas


async def test_la_pantalla_de_consentimiento_del_ranking_lleva_markdown(
    servicios_con_teclado: tuple[Services, BotConTeclado], contexto_con_teclado: ContextoFalso
) -> None:
    """`ajustes.ranking_aviso_activar` lleva "*cada persona*" en negrita a propósito: sin
    `parse_mode="Markdown"` los asteriscos se veían en crudo en un mensaje de consentimiento
    sobre datos personales (re-revisión, cosmético).
    """
    servicio, bot = servicios_con_teclado
    await servicio.admins.link(CHAT, 7)
    contexto_con_teclado.user_data = {}
    await on_callback_ajustes(
        update_callback(f"rank:{CHAT}:confirmar"), cast(Any, contexto_con_teclado)
    )
    assert bot.parse_modes[-1] == "Markdown"
    assert "*" in bot.enviados[-1][1]


async def test_pulsar_activar_ranking_no_activa_nada_hasta_confirmar(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"rank:{CHAT}:confirmar"), cast(Any, contexto))
    config = servicio.rules.get(CHAT)
    assert config is not None and config.ranking_enabled is False
    assert not any(destino == CHAT for destino, _ in bot.enviados)


async def test_pulsar_no_en_la_confirmacion_de_ranking_no_activa_ni_anuncia(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {}
    # El botón "No" de esa pantalla es exactamente CB_AJUSTES: vuelve a ajustes sin más,
    # porque el ranking nunca llegó a activarse y no hay nada que desactivar ni anunciar.
    await on_callback_ajustes(update_callback(f"set:{CHAT}"), cast(Any, contexto))
    config = servicio.rules.get(CHAT)
    assert config is not None and config.ranking_enabled is False
    assert not any(destino == CHAT for destino, _ in bot.enviados)


async def test_cambiar_el_cooldown(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"cd:{CHAT}:60"), cast(Any, contexto))
    config = servicio.rules.get(CHAT)
    assert config is not None and config.default_cooldown_s == 60


async def test_borrar_todos_los_datos_del_grupo(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"wipe:{CHAT}:si"), cast(Any, contexto))
    assert servicio.rules.get(CHAT) is None
    assert await servicio.rules.list_rules(CHAT) == []


async def test_el_boton_de_borrar_del_panel_pide_confirmacion(
    servicios_con_teclado: tuple[Services, BotConTeclado], contexto_con_teclado: ContextoFalso
) -> None:
    servicio, bot = servicios_con_teclado
    await servicio.admins.link(CHAT, 7)
    contexto_con_teclado.user_data = {}
    await on_callback_ajustes(update_callback(f"set:{CHAT}"), cast(Any, contexto_con_teclado))
    datas = _callback_datas(bot.teclados[-1])
    assert f"wipe:{CHAT}:confirmar" in datas
    assert f"wipe:{CHAT}:si" not in datas


async def test_pulsar_borrar_no_borra_nada_hasta_confirmar(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """La prueba de que la confirmación se había perdido en el ensamblaje: antes de este
    arreglo, el botón del panel llevaba directamente aquí con `valor="si"` (revisión final,
    hallazgo §3).
    """
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"wipe:{CHAT}:confirmar"), cast(Any, contexto))
    assert servicio.rules.get(CHAT) is not None
    assert await servicio.rules.list_rules(CHAT) != []


async def test_pulsar_no_en_la_confirmacion_de_borrado_vuelve_a_ajustes_sin_borrar(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"wipe:{CHAT}:no"), cast(Any, contexto))
    assert servicio.rules.get(CHAT) is not None
    assert await servicio.rules.list_rules(CHAT) != []


async def test_pulsar_si_en_la_confirmacion_de_borrado_borra(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"wipe:{CHAT}:si"), cast(Any, contexto))
    assert servicio.rules.get(CHAT) is None


async def test_un_titulo_con_guion_bajo_y_asterisco_llega_escapado(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Regresión de la revisión final, hallazgo §2: un título con `_` o `*` sin escapar
    convierte el envío con parse_mode="Markdown" en un "Can't parse entities" y deja la
    pantalla de ajustes (y su botón de volver) sin poder enviarse.
    """
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.ensure_group(CHAT, "Cerveceros_2026*Fiesta")
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"set:{CHAT}"), cast(Any, contexto))
    texto = bot.enviados[-1][1]
    assert "Cerveceros\\_2026\\*Fiesta" in texto
    assert bot.parse_modes[-1] == "Markdown"


async def test_quien_no_es_admin_no_puede_tocar_los_ajustes(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    bot.status_miembro = "member"
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"rank:{CHAT}:1"), cast(Any, contexto))
    config = servicio.rules.get(CHAT)
    assert config is not None and config.ranking_enabled is False
