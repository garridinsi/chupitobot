"""Qué mensajes ya han contado, para que editar no cuente dos veces. Solo en memoria."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable

# Telegram permite editar mensajes de grupo durante 48 h; más allá no hay ediciones que vigilar.
VIGENCIA_S = 48 * 3600
# Tope duro: la memoria no puede crecer con un grupo muy activo. Cada entrada es una tupla de
# dos enteros y un instante, sin rastro del texto.
MAX_ENTRADAS = 50_000


class CountedMessages:
    """Recuerda `(chat_id, message_id)` de los mensajes que ya acertaron una regla.

    Sirve a D9: una edición cuenta solo si el mensaje original no había acertado, de modo que
    escribir mal, corregir y que salte funciona, pero editar cincuenta veces no infla el
    marcador. No guarda texto ni autor (D10). Reiniciar el bot lo vacía (como D13): a lo sumo,
    una edición de un mensaje ya contado puede contar una vez más tras un reinicio.
    """

    __slots__ = ("_clock", "_vistos")

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._vistos: OrderedDict[tuple[int, int], float] = OrderedDict()

    def ya_conto(self, chat_id: int, message_id: int) -> bool:
        vence = self._vistos.get((chat_id, message_id))
        return vence is not None and self._clock() < vence

    def marcar(self, chat_id: int, message_id: int) -> None:
        clave = (chat_id, message_id)
        self._vistos[clave] = self._clock() + VIGENCIA_S
        self._vistos.move_to_end(clave)
        # El orden de inserción es el de vencimiento: purgar es mirar solo la cabeza.
        ahora = self._clock()
        while self._vistos:
            primera, vence = next(iter(self._vistos.items()))
            if ahora >= vence or len(self._vistos) > MAX_ENTRADAS:
                del self._vistos[primera]
            else:
                break
