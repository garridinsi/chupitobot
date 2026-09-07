from chupitobot.matching.matcher import CompiledRule, RuleIndex


def regla(
    rule_id: int,
    palabra: str,
    emoji: str,
    position: int,
    cooldown_s: int = 0,
) -> CompiledRule:
    return CompiledRule(
        rule_id=rule_id,
        phrase_norm=palabra,
        emoji=emoji,
        position=position,
        cooldown_s=cooldown_s,
    )


def test_un_indice_vacio_es_falsy() -> None:
    assert not RuleIndex([])


def test_encuentra_una_palabra() -> None:
    indice = RuleIndex([regla(1, "cerveza", "🍾", 0)])
    assert [r.rule_id for r in indice.match(["quiero", "una", "cerveza"])] == [1]


def test_no_encuentra_nada_si_no_hay_coincidencia() -> None:
    indice = RuleIndex([regla(1, "cerveza", "🍾", 0)])
    assert indice.match(["quiero", "agua"]) == []


def test_devuelve_las_coincidencias_ordenadas_por_posicion() -> None:
    indice = RuleIndex([regla(1, "cerveza", "🍾", 5), regla(2, "chupito", "🥴", 1)])
    assert [r.rule_id for r in indice.match(["cerveza", "y", "chupito"])] == [2, 1]


def test_una_palabra_repetida_solo_cuenta_una_vez() -> None:
    indice = RuleIndex([regla(1, "cerveza", "🍾", 0)])
    assert [r.rule_id for r in indice.match(["cerveza", "cerveza", "cerveza"])] == [1]


def test_desempate_estable_por_rule_id_cuando_la_posicion_coincide() -> None:
    indice = RuleIndex([regla(9, "a", "🍾", 3), regla(4, "b", "🥴", 3)])
    assert [r.rule_id for r in indice.match(["a", "b"])] == [4, 9]
