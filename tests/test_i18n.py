import json
from pathlib import Path

from chupitobot.i18n import IDIOMAS, resolve_language, t


def _cargar(idioma: str) -> dict[str, str]:
    ruta = Path(__file__).parent.parent / "src" / "chupitobot" / "i18n" / f"{idioma}.json"
    return json.loads(ruta.read_text(encoding="utf-8"))


def test_todos_los_idiomas_tienen_exactamente_las_mismas_claves() -> None:
    """Una cadena sin traducir es un bug que solo se ve en producción y en el idioma que
    nadie del equipo usa. Este test lo convierte en un fallo de CI."""
    claves = {idioma: set(_cargar(idioma)) for idioma in IDIOMAS}
    referencia = claves["es"]
    for idioma, propias in claves.items():
        faltan = referencia - propias
        sobran = propias - referencia
        assert propias == referencia, f"{idioma}: faltan {faltan}, sobran {sobran}"


def test_traduce_a_cada_idioma() -> None:
    assert t("start.bienvenida", "es") != t("start.bienvenida", "en")


def test_interpola_parametros() -> None:
    resultado = t("panel.regla_creada", "es", palabra="cerveza", emoji="🍾")
    assert "cerveza" in resultado
    assert "🍾" in resultado


def test_idioma_desconocido_cae_en_ingles() -> None:
    assert t("start.bienvenida", "xx") == t("start.bienvenida", "en")
    assert t("start.bienvenida", None) == t("start.bienvenida", "en")


def test_resolve_language_acepta_los_codigos_regionales_de_telegram() -> None:
    assert resolve_language("es-ES") == "es"
    assert resolve_language("es") == "es"
    assert resolve_language("en-GB") == "en"
    assert resolve_language("de") == "en"
    assert resolve_language(None) == "en"


def test_una_clave_inexistente_devuelve_la_clave_en_lugar_de_reventar() -> None:
    assert t("no.existe", "es") == "no.existe"
