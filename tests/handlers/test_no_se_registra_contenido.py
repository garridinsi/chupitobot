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
subpaquetes como `handlers/panel/`) y falla si alguna llamada a un logger recibe, en
cualquier profundidad de la expresión, un nombre o un atributo que huela a contenido de
chat. No hace falta que ningún test dinámico dispare esa línea: basta con que exista en el
código fuente.

Reconoce una llamada como "logger" de forma deliberadamente laxa (mejor un falso positivo,
que se arregla renombrando una variable, que un falso negativo, que es una fuga real):
- el método es uno de `debug/info/warning/warn/error/exception/critical/log`, y
- el receptor es un `Name` cuyo id contiene "log" (`logger`, `log`, `LOGGER`, `_log`,
  `mi_logger`...), o un `Attribute` cuyo nombre contiene "log" (`self.log`, `app.logger`),
  o una llamada a `getLogger(...)` en línea (`logging.getLogger(__name__).info(...)`).

Y baja recursivamente por dentro de cada argumento (con `ast.walk`), no solo mira el nodo
inmediato, para cazar el contenido envuelto en una expresión: concatenación (`"x: " + texto`),
conversión (`str(texto)`, `"{}".format(texto)`) o f-string (`f"x: {texto}"`).

## Lo que este portero NO caza

Si alguien hace `t = mensaje.text` y más adelante, en otra línea, `logger.info(t)`, este test
no lo detecta. Eso es seguimiento de flujo de datos entre nombres, no análisis sintáctico de
una expresión, y ningún analizador de AST razonable lo resuelve sin arrastrar prácticamente
un intérprete completo. No se ha intentado resolver aquí. Las otras tres defensas (el filtro
de logging, la disciplina de no pasar nunca contenido a una variable de vida larga, y la
revisión humana) siguen siendo necesarias; este portero cubre el caso más común y más fácil
de cometer por descuido, no todos los casos posibles.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_NOMBRES_PROHIBIDOS = frozenset({"texto", "mensaje", "update", "message", "caption"})
_ATRIBUTOS_PROHIBIDOS = frozenset({"text", "caption"})
_METODOS_DE_LOG = frozenset(
    {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}
)

_DIRECTORIO_HANDLERS = Path(__file__).resolve().parents[2] / "src" / "chupitobot" / "handlers"


def _es_llamada_a_get_logger(nodo: ast.expr) -> bool:
    """`logging.getLogger(...)` o `getLogger(...)`, para pillar el logger en línea."""
    if not isinstance(nodo, ast.Call):
        return False
    func = nodo.func
    if isinstance(func, ast.Name):
        return func.id == "getLogger"
    return isinstance(func, ast.Attribute) and func.attr == "getLogger"


def _es_receptor_de_logger(nodo: ast.expr) -> bool:
    """¿Esto de lo que se llama el método parece un logger?

    Deliberadamente laxo: cualquier nombre o atributo que contenga "log", o una llamada a
    getLogger en línea. Un falso positivo aquí se arregla renombrando una variable; un falso
    negativo es una fuga que no se detecta.
    """
    if isinstance(nodo, ast.Name):
        return "log" in nodo.id.lower()
    if isinstance(nodo, ast.Attribute):
        return "log" in nodo.attr.lower()
    return _es_llamada_a_get_logger(nodo)


def _es_llamada_a_logger(nodo: ast.Call) -> bool:
    return (
        isinstance(nodo.func, ast.Attribute)
        and nodo.func.attr in _METODOS_DE_LOG
        and _es_receptor_de_logger(nodo.func.value)
    )


def _culpables_en(argumento: ast.expr) -> list[str]:
    """Recorre el argumento entero, no solo su nodo inmediato.

    Así se cazan la concatenación (`BinOp`), la conversión (`Call` de `str()`/`.format()`) y
    el f-string (`JoinedStr`): todos ellos envuelven el nombre o atributo prohibido varios
    niveles por debajo del argumento tal cual aparece en la llamada.
    """
    culpables = []
    for nodo in ast.walk(argumento):
        if isinstance(nodo, ast.Name) and nodo.id in _NOMBRES_PROHIBIDOS:
            culpables.append(nodo.id)
        elif isinstance(nodo, ast.Attribute) and nodo.attr in _ATRIBUTOS_PROHIBIDOS:
            culpables.append(nodo.attr)
    return culpables


def _hallazgos_en_arbol(arbol: ast.AST, nombre_fichero: str) -> list[str]:
    hallazgos = []
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.Call) or not _es_llamada_a_logger(nodo):
            continue
        assert isinstance(nodo.func, ast.Attribute)
        argumentos = list(nodo.args) + [palabra_clave.value for palabra_clave in nodo.keywords]
        for argumento in argumentos:
            for culpable in _culpables_en(argumento):
                hallazgos.append(
                    f"{nombre_fichero}:{nodo.lineno}: logger.{nodo.func.attr}(...) recibe "
                    f"'{culpable}', que puede llevar contenido de chats"
                )
    return hallazgos


def _hallazgos_en(codigo: str) -> list[str]:
    """Analiza un fragmento de código suelto. Para los tests del propio detector."""
    arbol = ast.parse(codigo, filename="<fragmento>")
    return _hallazgos_en_arbol(arbol, "<fragmento>")


def _archivos_python() -> list[Path]:
    return sorted(_DIRECTORIO_HANDLERS.rglob("*.py"))


@pytest.mark.parametrize(
    "ruta",
    _archivos_python(),
    ids=lambda p: str(p.relative_to(_DIRECTORIO_HANDLERS)),
)
def test_ningun_logger_de_handlers_recibe_contenido_de_chat(ruta: Path) -> None:
    arbol = ast.parse(ruta.read_text(encoding="utf-8"), filename=str(ruta))
    hallazgos = _hallazgos_en_arbol(arbol, str(ruta))
    assert not hallazgos, "\n".join(hallazgos)


@pytest.mark.parametrize(
    "fragmento",
    [
        'log.info("%s", texto)',
        'logging.getLogger(__name__).info("%s", texto)',
        'self.log.warning("%s", mensaje)',
        'logger.log(logging.INFO, "%s", texto)',
        'logger.info("recibido: " + texto)',
        'logger.info(str(texto))',
        'logger.info("recibido: {}".format(texto))',
        'logger.info(f"recibido: {texto}")',
        'logger.info("%s", update.message.text)',
    ],
)
def test_el_portero_caza_todas_estas_formas(fragmento: str) -> None:
    assert _hallazgos_en(fragmento), f"se le escapó: {fragmento}"


@pytest.mark.parametrize(
    "fragmento",
    [
        'logger.info("regla %s desactivada en el grupo %s", rule_id, chat_id)',
        'logger.warning("fallo %s", type(error).__name__)',
        "resultado = procesar(texto)",
    ],
)
def test_el_portero_no_da_falsos_positivos(fragmento: str) -> None:
    assert not _hallazgos_en(fragmento)
