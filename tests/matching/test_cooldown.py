from chupitobot.matching.cooldown import CooldownTracker, pick_reaction
from chupitobot.matching.matcher import CompiledRule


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
    tracker.mark(r)
    assert tracker.is_active(r) is False


def test_el_cooldown_se_activa_al_marcar_y_expira_con_el_tiempo() -> None:
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    r = regla(1, 0, cooldown_s=60)
    assert tracker.is_active(r) is False
    tracker.mark(r)
    assert tracker.is_active(r) is True
    reloj.avanza(59)
    assert tracker.is_active(r) is True
    reloj.avanza(2)
    assert tracker.is_active(r) is False


def test_pick_reaction_elige_la_de_menor_posicion() -> None:
    tracker = CooldownTracker(clock=RelojFalso())
    elegida = pick_reaction([regla(2, 1, 0), regla(1, 5, 0)], tracker)
    assert elegida is not None
    assert elegida.rule_id == 2


def test_pick_reaction_pasa_el_turno_si_la_primera_esta_en_cooldown() -> None:
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    primera, segunda = regla(1, 0, cooldown_s=60), regla(2, 1, cooldown_s=0)
    tracker.mark(primera)
    elegida = pick_reaction([primera, segunda], tracker)
    assert elegida is not None
    assert elegida.rule_id == 2


def test_pick_reaction_devuelve_none_si_todas_estan_en_cooldown() -> None:
    reloj = RelojFalso()
    tracker = CooldownTracker(clock=reloj)
    reglas = [regla(1, 0, cooldown_s=60), regla(2, 1, cooldown_s=60)]
    for r in reglas:
        tracker.mark(r)
    assert pick_reaction(reglas, tracker) is None


def test_forget_limpia_el_estado_de_una_regla_borrada() -> None:
    tracker = CooldownTracker(clock=RelojFalso())
    r = regla(1, 0, cooldown_s=60)
    tracker.mark(r)
    tracker.forget(1)
    assert tracker.is_active(r) is False
