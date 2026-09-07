# Contribuir a ChupitoBot

## Entorno

```bash
uv sync --all-extras
cp .env.example .env   # y pon un BOT_TOKEN de pruebas, nunca el de una instancia real
uv run pytest
uv run ruff check .
uv run mypy
```

Python `>=3.13,<3.14`. Todo comando se ejecuta con `uv run`, no con el intérprete del
sistema.

## Cómo se trabaja aquí

- **TDD.** El test se escribe antes que el código que lo hace pasar. Un cambio sin test que
  lo cubra no se acepta, salvo que sea puramente documental.
- **`ruff check .` y `uv run mypy` tienen que quedar limpios** antes de cualquier commit. No
  hay excepciones ni `# type: ignore` sin justificar en un comentario.
- Commits en español, en imperativo, con prefijo convencional (`feat:`, `fix:`, `test:`,
  `docs:`, `chore:`).
- `matching/`, `services/` y `db/` no importan `telegram`, salvo `services/admins.py` (que
  necesita el `Bot` para consultar quién es administrador) y `telegram.constants` (tabla de
  constantes sin E/S, importable desde cualquier sitio). Es lo que permite testear esos
  módulos sin levantar nada de Telegram.
- Los emoji admitidos son exclusivamente `list(telegram.constants.ReactionEmoji)`. Nunca una
  lista escrita a mano.
- Cero cadenas de cara al usuario escritas directamente en el código: todas pasan por
  `t()` (`src/chupitobot/i18n/`), en español y en inglés.

## La regla intocable: nada de contenido de chats en disco

Este proyecto existe con la promesa de que, aunque recibe el texto de todos los mensajes de
un grupo, no guarda ni registra nada de ese contenido. Es su rasgo distintivo. Ninguna
aportación puede debilitar eso, aunque sea sin querer:

- Ninguna tabla nueva guarda texto de mensajes, identificadores de mensajes, ni marcas de
  tiempo por evento.
- Ningún `logger` recibe un `Update`, un `Message`, ni una variable que contenga texto de
  chat (directamente, concatenada, convertida a `str()` o metida en un f-string).
- Prohibidos los f-strings dentro de llamadas al logger; ruff lo impone con `G004`. Es lo
  que hace verificable el filtro: si todo el logging pasa por `%s` + argumentos, el filtro
  puede inspeccionar esos argumentos antes de que se formateen.

Esto está defendido por tres capas, no por una sola:

1. `src/chupitobot/logging_safety.py` — el filtro dinámico y el `error_handler` que no
   vuelca el update.
2. [`tests/handlers/test_no_se_registra_contenido.py`](tests/handlers/test_no_se_registra_contenido.py)
   — portero estático que analiza el AST de `handlers/` en busca de logging sospechoso,
   exista o no un test que lo ejecute.
3. [`tests/handlers/test_group_privacidad.py`](tests/handlers/test_group_privacidad.py) —
   portero dinámico: envía un mensaje con la cadena `SECRETO123` por la ruta caliente real y
   comprueba que no aparece en ningún log ni en ninguna tabla.

**Si tu cambio toca `logging_safety.py`, la ruta caliente de `handlers/group.py`, o
cualquier sitio por el que pase texto de un mensaje, tienes que romper el test de privacidad
a propósito antes de darlo por bueno.** Es la única forma de comprobar que sigue vivo y no
está pasando en verde por casualidad. Para hacerlo:

1. Añade temporalmente algo como `logger.info("%s", texto)` (o cualquier otra vía por la que
   se te ocurra que el contenido podría colarse) en el punto que has tocado.
2. Ejecuta `uv run pytest tests/handlers/test_group_privacidad.py
   tests/handlers/test_no_se_registra_contenido.py`.
3. Confirma que al menos uno de los dos tests falla, y por qué falla (léete el mensaje de
   aserción; te dice qué cazó y dónde).
4. Quita la línea que has añadido y vuelve a ejecutar los tests para confirmar que quedan en
   verde otra vez.

Si tras hacer esto ningún test se pone en rojo, el sistema de defensa tiene un agujero: no
sigas con el cambio, arregla primero el portero.

## Licencia de las aportaciones

El proyecto es AGPL-3.0-or-later (ver [`LICENSE`](LICENSE)). Al enviar una contribución,
aceptas que se publique bajo esa misma licencia.
