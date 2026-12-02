from chupitobot.matching.counted import MAX_ENTRADAS, VIGENCIA_S, CountedMessages


class _Reloj:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def test_recuerda_el_mensaje_marcado_y_no_otros() -> None:
    c = CountedMessages()
    c.marcar(1, 10)
    assert c.ya_conto(1, 10)
    assert not c.ya_conto(1, 11)
    assert not c.ya_conto(2, 10)


def test_olvida_tras_la_vigencia() -> None:
    reloj = _Reloj()
    c = CountedMessages(reloj)
    c.marcar(1, 10)
    reloj.t = VIGENCIA_S + 1
    assert not c.ya_conto(1, 10)
    c.marcar(1, 11)
    assert len(c._vistos) == 1


def test_el_tamaño_esta_acotado() -> None:
    c = CountedMessages()
    for i in range(MAX_ENTRADAS + 100):
        c.marcar(1, i)
    assert len(c._vistos) <= MAX_ENTRADAS
    assert c.ya_conto(1, MAX_ENTRADAS + 99)
    assert not c.ya_conto(1, 0)
