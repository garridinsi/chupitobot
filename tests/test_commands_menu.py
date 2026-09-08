"""Tarea 20: publicar el menú de comandos según el rol.

Sin llamar a la API real: `BotFalso` de aquí solo registra las llamadas a `set_my_commands`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from telegram import BotCommand
from telegram.error import TelegramError
from telegram.ext import CommandHandler

from chupitobot.app import construir_aplicacion
from chupitobot.commands_menu import REPARTO_POR_AMBITO, publicar_comandos
from chupitobot.config import Settings
from chupitobot.i18n import IDIOMAS, t


@dataclass
class BotFalsoDeComandos:
    """Solo lo que necesita este módulo: registrar las llamadas a `set_my_commands`."""

    llamadas: list[dict[str, Any]] = field(default_factory=list)
    error_a_lanzar: Exception | None = None

    async def set_my_commands(
        self,
        commands: list[BotCommand],
        scope: Any = None,
        language_code: str | None = None,
    ) -> bool:
        if self.error_a_lanzar is not None:
            raise self.error_a_lanzar
        self.llamadas.append(
            {
                "commands": list(commands),
                "scope": scope,
                "language_code": language_code,
            }
        )
        return True


async def test_se_publican_tres_ambitos_por_dos_idiomas_con_su_language_code() -> None:
    bot = BotFalsoDeComandos()
    await publicar_comandos(bot)  # type: ignore[arg-type]

    assert len(bot.llamadas) == 3 * len(IDIOMAS)
    idiomas_vistos = {llamada["language_code"] for llamada in bot.llamadas}
    assert idiomas_vistos == set(IDIOMAS)


async def test_el_ambito_de_administradores_repite_los_comandos_comunes_ademas_de_config() -> None:
    """Los ámbitos de Telegram no se acumulan: el más específico sustituye por completo al
    general. Si aquí solo se publicara `config`, un admin perdería /marcador, /olvidame,
    /help y /privacy del menú. Esta repetición es obligatoria, no limpieza pendiente."""
    bot = BotFalsoDeComandos()
    await publicar_comandos(bot)  # type: ignore[arg-type]

    llamada_admins = next(
        llamada
        for llamada in bot.llamadas
        if type(llamada["scope"]).__name__ == "BotCommandScopeAllChatAdministrators"
        and llamada["language_code"] == "es"
    )
    nombres = {c.command for c in llamada_admins["commands"]}
    assert nombres == {"config", "marcador", "olvidame", "help", "privacy"}


async def test_el_ambito_de_grupo_no_incluye_config() -> None:
    bot = BotFalsoDeComandos()
    await publicar_comandos(bot)  # type: ignore[arg-type]

    llamada_grupo = next(
        llamada
        for llamada in bot.llamadas
        if type(llamada["scope"]).__name__ == "BotCommandScopeAllGroupChats"
        and llamada["language_code"] == "es"
    )
    nombres = {c.command for c in llamada_grupo["commands"]}
    assert "config" not in nombres
    assert nombres == {"marcador", "olvidame", "help", "privacy"}


async def test_el_ambito_privado_incluye_marcador_pero_no_config() -> None:
    """`/marcador` funciona por privado desde que se puede consultar el marcador de los
    grupos de los que se es miembro sin ensuciar el grupo (ver handlers/scoreboard.py).
    `/config` sigue sin tener sentido fuera de un grupo: configura ESE grupo."""
    bot = BotFalsoDeComandos()
    await publicar_comandos(bot)  # type: ignore[arg-type]

    llamada_privado = next(
        llamada
        for llamada in bot.llamadas
        if type(llamada["scope"]).__name__ == "BotCommandScopeAllPrivateChats"
        and llamada["language_code"] == "es"
    )
    nombres = {c.command for c in llamada_privado["commands"]}
    assert "marcador" in nombres
    assert "config" not in nombres
    assert nombres == {"start", "marcador", "help", "privacy"}


def test_todos_los_comandos_publicados_corresponden_a_un_commandhandler_registrado() -> None:
    """No se compara con una lista escrita a mano: se inspecciona la app de verdad. Publicar
    un comando que no existe es una promesa rota en el menú de Telegram."""
    app = construir_aplicacion(Settings(bot_token="123:abc", _env_file=None))
    registrados = {
        comando
        for grupo in app.handlers.values()
        for h in grupo
        if isinstance(h, CommandHandler)
        for comando in h.commands
    }

    publicados = {comando for ambito in REPARTO_POR_AMBITO.values() for comando in ambito}
    assert publicados <= registrados


async def test_un_telegramerror_al_publicar_no_propaga() -> None:
    bot = BotFalsoDeComandos(error_a_lanzar=TelegramError("caído"))
    await publicar_comandos(bot)  # type: ignore[arg-type]  # no debe lanzar


def test_cada_comando_publicado_tiene_su_clave_de_descripcion_en_los_dos_idiomas() -> None:
    for ambito in REPARTO_POR_AMBITO.values():
        for comando in ambito:
            clave = f"comando.{comando}"
            for idioma in IDIOMAS:
                descripcion = t(clave, idioma)
                assert descripcion != clave, f"falta {clave} en {idioma}"
                assert len(descripcion) <= 256
