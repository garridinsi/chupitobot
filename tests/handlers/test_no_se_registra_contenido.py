"""Portero estático: ¿alguien ha escrito, en cualquier punto de `handlers/`, un logger que
reciba contenido de chats?

Las otras tres defensas del proyecto no responden a esa pregunta:

- `NoChatContentFilter` es dinámica: solo actúa sobre lo que de verdad se ejecuta en un test
  o en producción, en ese momento concreto. Si nadie ejerce esa línea, no la ve.
- La regla `G004` de ruff es sintáctica pero limitada: prohíbe f-strings en el logger para
  que todo llegue como argumento inspeccionable, pero no mira qué variable es ese argumento.
  `logger.info("mensaje recibido: %s", texto)` pasa G004 sin problema.
- Los tests de privacidad (`test_group_privacidad.py`) son dinámicos: prueban un camino de
  ejecución concreto con datos concretos, no "todas las llamadas a logger que existan hoy en
  el paquete".

Este test recorre el AST de cada módulo de `chupitobot.handlers` (recursivo, incluye
subpaquetes como `handlers/panel/`) y falla si alguna llamada a
`logger.debug/info/warning/error/exception/critical` recibe como argumento un nombre que
huela a contenido de chat (`texto`, `mensaje`, `update`, `message`) o un acceso a atributo
que lo sea (`.text`, `.caption`). No hace falta que ningún test dinámico dispare esa línea:
basta con que exista en el código fuente.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_NOMBRES_PROHIBIDOS = frozenset({"texto", "mensaje", "update", "message"})
_ATRIBUTOS_PROHIBIDOS = frozenset({"text", "caption"})
_METODOS_DE_LOG = frozenset({"debug", "info", "warning", "error", "exception", "critical"})

_DIRECTORIO_HANDLERS = Path(__file__).resolve().parents[2] / "src" / "chupitobot" / "handlers"


def _es_llamada_a_logger(nodo: ast.Call) -> bool:
    return (
        isinstance(nodo.func, ast.Attribute)
        and nodo.func.attr in _METODOS_DE_LOG
        and isinstance(nodo.func.value, ast.Name)
        and nodo.func.value.id == "logger"
    )


def _argumento_culpable(nodo: ast.expr) -> str | None:
    if isinstance(nodo, ast.Name) and nodo.id in _NOMBRES_PROHIBIDOS:
        return nodo.id
    if isinstance(nodo, ast.Attribute) and nodo.attr in _ATRIBUTOS_PROHIBIDOS:
        return nodo.attr
    return None


def _archivos_python() -> list[Path]:
    return sorted(_DIRECTORIO_HANDLERS.rglob("*.py"))


@pytest.mark.parametrize(
    "ruta",
    _archivos_python(),
    ids=lambda p: str(p.relative_to(_DIRECTORIO_HANDLERS)),
)
def test_ningun_logger_de_handlers_recibe_contenido_de_chat(ruta: Path) -> None:
    arbol = ast.parse(ruta.read_text(encoding="utf-8"), filename=str(ruta))
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.Call) or not _es_llamada_a_logger(nodo):
            continue
        assert isinstance(nodo.func, ast.Attribute)
        argumentos = list(nodo.args) + [palabra_clave.value for palabra_clave in nodo.keywords]
        for argumento in argumentos:
            culpable = _argumento_culpable(argumento)
            assert culpable is None, (
                f"{ruta}:{nodo.lineno}: logger.{nodo.func.attr}(...) recibe '{culpable}', "
                "que puede llevar contenido de chats"
            )
