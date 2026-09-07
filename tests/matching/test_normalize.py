import pytest

from chupitobot.matching.normalize import normalize_phrase, normalize_tokens


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("cerveza", ["cerveza"]),
        ("Cerveza", ["cerveza"]),
        ("CERVEZA", ["cerveza"]),
        ("cervezà", ["cerveza"]),
        ("¡Cerveza!", ["cerveza"]),
        ("una cerveza fría", ["una", "cerveza", "fria"]),
        ("no-alcohol", ["no", "alcohol"]),
        ("🍺 cerveza 🍺", ["cerveza"]),
        ("cerve\u200bza", ["cerveza"]),  # espacio de ancho cero en medio
        ("", []),
        ("   ", []),
        ("2 cervezas", ["2", "cervezas"]),
    ],
)
def test_tokeniza_y_normaliza(texto: str, esperado: list[str]) -> None:
    assert normalize_tokens(texto) == esperado


def test_la_enye_no_se_confunde_con_la_ene() -> None:
    # NFKD descompone 'ñ' en 'n' + tilde combinante. Si se quitan todos los diacríticos sin
    # protegerla, 'año' y 'ano' pasan a ser la misma palabra. En este bot eso no es un bug
    # gracioso, es EL bug.
    assert normalize_tokens("año") == ["año"]
    assert normalize_tokens("AÑO") == ["año"]
    assert normalize_tokens("ano") == ["ano"]
    assert normalize_tokens("año") != normalize_tokens("ano")


def test_la_ce_cedilla_se_conserva() -> None:
    assert normalize_tokens("François") == ["françois"]
    assert normalize_tokens("François") != normalize_tokens("francois")


def test_normalize_phrase_une_los_tokens() -> None:
    assert normalize_phrase("  ¡Una CERVEZA fría!  ") == "una cerveza fria"
    assert normalize_phrase("Cerveza") == "cerveza"
