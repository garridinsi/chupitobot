from chupitobot.matching.cooldown import _PURGA_CADA, CooldownTracker, pick_reaction
from chupitobot.matching.matcher import CompiledRule

USUARIO_A = 7
USUARIO_B = 8


class RelojFalso:
    def __init__(self) -> None:
        self.ahora = 1000.0

    def __call__(self) -> float:
        return self.ahora

    def avanza(self, segundos: float) -> None:
        self.ahora += segundos


def regla(rule_id: int, position: int, cooldown_s: int) -> CompiledRule:
    return CompiledRule(
        rule_id=rule_id, phrase_norm=f"p{rule_id}", emoji="🍾", position=position,
        cooldown_s=cooldown_s,
    )


def test_sin_cooldown_nunca_esta_activo() -> None:
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    r = regla(1, 0, cooldown_s=0)
    tracker.mark(r, USUARIO_A)
    assert tracker.is_active(r, USUARIO_A) is False


def test_el_cooldown_se_activa_al_marcar_y_expira_con_el_tiempo() -> None:
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    r = regla(1, 0, cooldown_s=60)
    assert tracker.is_active(r, USUARIO_A) is False
    tracker.mark(r, USUARIO_A)
    assert tracker.is_active(r, USUARIO_A) is True
    reloj.avanza(59)
    assert tracker.is_active(r, USUARIO_A) is True
    reloj.avanza(2)
    assert tracker.is_active(r, USUARIO_A) is False


def test_la_misma_persona_repitiendo_la_palabra_no_reacciona_la_segunda_vez() -> None:
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    r = regla(1, 0, cooldown_s=60)
    tracker.mark(r, USUARIO_A)
    assert tracker.is_active(r, USUARIO_A) is True


def test_dos_personas_distintas_dentro_del_cooldown_reaccionan_las_dos() -> None:
    """El test que define la funcionalidad nueva: el cooldown es por persona, no por regla."""
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    r = regla(1, 0, cooldown_s=60)
    tracker.mark(r, USUARIO_A)
    assert tracker.is_active(r, USUARIO_B) is False
    elegida = pick_reaction([r], tracker, USUARIO_B)
    assert elegida is not None
    assert elegida.rule_id == 1


def test_el_cooldown_expira_de_forma_independiente_por_persona() -> None:
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    r = regla(1, 0, cooldown_s=60)
    tracker.mark(r, USUARIO_A)
    reloj.avanza(30)
    tracker.mark(r, USUARIO_B)

    reloj.avanza(31)  # A lleva 61s, B lleva 31s
    assert tracker.is_active(r, USUARIO_A) is False
    assert tracker.is_active(r, USUARIO_B) is True

    reloj.avanza(30)  # B lleva 61s
    assert tracker.is_active(r, USUARIO_B) is False


def test_pick_reaction_elige_la_de_menor_posicion() -> None:
    tracker = CooldownTracker(clock=RelojFalso())
    elegida = pick_reaction([regla(2, 1, 0), regla(1, 5, 0)], tracker, USUARIO_A)
    assert elegida is not None
    assert elegida.rule_id == 2


def test_pick_reaction_pasa_el_turno_si_la_primera_esta_en_cooldown() -> None:
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    primera, segunda = regla(1, 0, cooldown_s=60), regla(2, 1, cooldown_s=0)
    tracker.mark(primera, USUARIO_A)
    elegida = pick_reaction([primera, segunda], tracker, USUARIO_A)
    assert elegida is not None
    assert elegida.rule_id == 2


def test_pick_reaction_devuelve_none_si_todas_estan_en_cooldown() -> None:
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    reglas = [regla(1, 0, cooldown_s=60), regla(2, 1, cooldown_s=60)]
    for r in reglas:
        tracker.mark(r, USUARIO_A)
    assert pick_reaction(reglas, tracker, USUARIO_A) is None


def test_forget_limpia_el_estado_de_una_regla_borrada() -> None:
    tracker = CooldownTracker(clock=RelojFalso())
    r = regla(1, 0, cooldown_s=60)
    tracker.mark(r, USUARIO_A)
    tracker.forget(1)
    assert tracker.is_active(r, USUARIO_A) is False


def test_forget_borra_las_entradas_de_todas_las_personas() -> None:
    tracker = CooldownTracker(clock=RelojFalso())
    r = regla(1, 0, cooldown_s=60)
    tracker.mark(r, USUARIO_A)
    tracker.mark(r, USUARIO_B)
    otra = regla(2, 1, cooldown_s=60)
    tracker.mark(otra, USUARIO_A)

    tracker.forget(1)

    assert tracker.is_active(r, USUARIO_A) is False
    assert tracker.is_active(r, USUARIO_B) is False
    # forget(1) no debe tocar el estado de otras reglas.
    assert tracker.is_active(otra, USUARIO_A) is True


def test_la_purga_oportunista_no_deja_crecer_el_diccionario_sin_techo() -> None:
    """Tras marcar muchas entradas de cooldown corto y avanzar el reloj más allá de todas
    ellas, el barrido amortizado dentro de `mark` debe descartar las que ya expiraron: el
    tamaño real de la estructura interna no debe seguir creciendo con marcas sobre
    entradas ya vencidas."""
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    r = regla(1, 0, cooldown_s=1)

    for user_id in range(_PURGA_CADA):
        tracker.mark(r, user_id)
    assert len(tracker._vence) == _PURGA_CADA

    reloj.avanza(2)  # todas las entradas anteriores han expirado

    # Una tanda más de marcas dispara al menos un barrido oportunista.
    for user_id in range(_PURGA_CADA, 2 * _PURGA_CADA):
        tracker.mark(r, user_id)

    # Si no purgara nada, tendríamos 2 * _PURGA_CADA entradas. Solo deben sobrevivir las
    # de la segunda tanda, que todavía no han expirado.
    assert len(tracker._vence) == _PURGA_CADA
