# ChupitoBot

Bot de Telegram, open source, que se añade a un grupo, y reacciona con un emoji a los
mensajes que contienen las palabras que el admin ha fijado, para invitar a los demás a
sumarse a la reacción. Además cuenta cuántas veces sale cada palabra.

```
Ana:    me tomaría una cerveza ahora mismo
ChupitoBot reacciona a ese mensaje con 🍾
Diego:  jaja se suma con el mismo emoji
```

El admin configura las palabras y sus emojis desde un panel privado, no dentro del grupo.

## Antes de nada: desactiva el privacy mode

Para poder reaccionar a los mensajes, ChupitoBot necesita leer **todos** los mensajes de
texto del grupo, no solo los que le mencionan o le responden. Por defecto, Telegram no deja
eso a ningún bot: hay que desactivarlo explícitamente en BotFather.

1. Habla con [@BotFather](https://t.me/BotFather).
2. `/mybots` → elige tu bot → `Bot Settings` → `Group Privacy`.
3. O directamente: `/setprivacy` → elige tu bot → `Disable`.

Si no haces esto, el bot se añade al grupo, no da ningún error, y sencillamente no reacciona
a nada, porque Telegram nunca le entrega los mensajes. Es el motivo número uno por el que un
despliegue nuevo "no funciona".

Este ajuste se puede activar más tarde sin perder configuración, pero mientras esté
activado el bot es sordo al grupo.

## Arranque rápido con Docker

```bash
docker run -d --name chupitobot \
  -e BOT_TOKEN=tu-token \
  -v chupito-data:/data \
  ghcr.io/garridinsi/chupitobot:latest
```

O con `docker-compose.yml`, copiando antes `.env.example` a `.env` y poniendo tu token:

```bash
cp .env.example .env
docker compose up -d
```

La base de datos SQLite vive en el volumen `/data`, así que sobrevive a que se recree el
contenedor. Las migraciones de Alembic se aplican solas al arrancar.

## Uso

- **`/config`** dentro del grupo: si eres administrador, el bot te abre por privado el panel
  para ese grupo. Ahí añades palabras, eliges el emoji de cada una, las reordenas, ajustas el
  tiempo de espera entre reacciones, el idioma del grupo, activas el ranking por persona o
  borras todos los datos del grupo.
- **`/marcador`** dentro del grupo: cuántas veces ha salido cada palabra, y si el ranking por
  persona está activado, quién más lo dice.
- **`/marcador`** en privado: te enseña, con botones, los grupos de los que eres miembro
  ahora mismo, y al elegir uno te manda su marcador por privado (sin ensuciar la
  conversación del grupo) más una línea con tu propio recuento en ese grupo.
- **`/olvidame`** dentro del grupo: borra tu recuento personal en ese grupo.
- **`/start`** en privado: lista los grupos donde eres admin y te lleva a su panel.
- **`/privacy`** y **`/help`**: qué guarda el bot y cómo se usa, en tu idioma.

### Reacciones encoladas, no perdidas

Telegram limita cuántos mensajes puede enviar un bot (unos 30 por segundo en total y 20 por
minuto y grupo). ChupitoBot encola y espacia sus reacciones para respetar ese límite en vez
de chocar con él, así que en un grupo muy activo una reacción puede tardar unos segundos en
aparecer en lugar de ser instantánea. Esto **no sustituye** al tiempo de espera entre
reacciones que se ajusta desde `/config`: ese cooldown es **por persona**, no por grupo — si
alguien repite la misma palabra varias veces seguidas, deja de reaccionarle hasta que pase el
tiempo fijado, pero eso no afecta a nadie más: si cinco personas distintas dicen la misma
palabra dentro de ese tiempo, las cinco reciben su reacción. Es una decisión de producto
(que una persona no llene el grupo de reacciones repitiendo una palabra, sin silenciar a un
grupo animado), mientras que el espaciado de arriba es puramente técnico: evita chocar con el
límite de la API de Telegram. Son dos mecanismos con propósitos distintos.

## Variables de entorno

Solo `BOT_TOKEN` es obligatoria. El resto tiene un valor por defecto razonable
(`src/chupitobot/config.py`):

| Variable | Por defecto | Qué hace |
|---|---|---|
| `BOT_TOKEN` | *(obligatoria)* | Token de BotFather. |
| `DATABASE_URL` | `sqlite+aiosqlite:///./chupitobot.db` | Cadena de conexión. La imagen Docker la fija a `/data/chupitobot.db`. |
| `MODE` | `polling` | `polling` o `webhook`. |
| `WEBHOOK_URL` | `""` | Obligatoria si `MODE=webhook`. |
| `WEBHOOK_LISTEN` | `0.0.0.0` | Dirección de escucha en modo webhook. |
| `WEBHOOK_PORT` | `8080` | Puerto de escucha en modo webhook. |
| `WEBHOOK_SECRET_TOKEN` | `""` | **Obligatoria si `MODE=webhook`.** Token secreto de Telegram para validar el webhook. |
| `LOG_LEVEL` | `INFO` | Nivel de log del proceso. |
| `RETENTION_DAYS` | `30` | Días de gracia antes de borrar los datos de un grupo del que se expulsó al bot. |
| `COUNTER_FLUSH_INTERVAL_S` | `10` | Cada cuánto se vuelcan a base de datos los contadores acumulados en memoria. |
| `ADMIN_CACHE_TTL_S` | `60` | Cuánto se cachea en memoria quién es admin de cada grupo. |
| `SUPER_ADMIN_IDS` | `""` | IDs numéricos de Telegram separados por comas (p. ej. `111111,222222`) con acceso de **superadministrador de solo lectura**: ven desde `/start` todos los grupos que el bot conoce, no solo los suyos, pero no pueden cambiar nada de un grupo del que no son admin de verdad. Vacío por defecto: quien se self-hostee no tiene superadministrador salvo que lo pida explícitamente aquí. |

Con `polling` (el modo por defecto) no hace falta dominio ni TLS: sirve para self-hosting
detrás de cualquier NAT.

Si usas `MODE=webhook`, pon siempre `WEBHOOK_SECRET_TOKEN`: sin él, Telegram no comprueba
quién llama a la URL del webhook, y quien la descubra puede inyectar updates falsos a nombre
de Telegram (hacer que el bot escriba en chats arbitrarios, borrar recuentos de cualquiera
vía `/olvidame`, etc.). El bot arranca igualmente sin el secreto, pero avisa con un
`logger.warning` en cuanto arranca en modo webhook sin él.

## Privacidad

Con el privacy mode desactivado, el bot recibe todos los mensajes del grupo. No guarda ni
registra el texto de ninguno: ni en la base de datos, ni en los logs. Guarda la
configuración que pone el admin (palabras, emojis, orden) y un contador numérico por
palabra; el ranking por persona es opcional y lo activa el admin. La promesa está construida
en el código, no es una declaración de intenciones, y hay tests que la comprueban rompiendo
el filtro de logs a propósito.

Detalle completo, tabla de qué se guarda y por qué, y cómo se defiende: [`PRIVACY.md`](PRIVACY.md).

## Emoji admitidos

Solo los que Telegram permite como reacción (`telegram.constants.ReactionEmoji`), 73 en
total. Se generan siempre desde el propio código, para que esta lista nunca quede vieja:

```bash
uv run python -c "from chupitobot.emoji import ALLOWED_EMOJI; print(' '.join(ALLOWED_EMOJI))"
```

```
👍 👎 ❤ 🔥 🥰 👏 😁 🤔 🤯 😱 🤬 😢 🎉 🤩 🤮 💩 🙏 👌 🕊 🤡 🥱 🥴 😍 🐳 ❤️‍🔥 🌚 🌭 💯 🤣 ⚡ 🍌 🏆 💔 🤨 😐 🍓 🍾 💋 🖕 😈 😴 😭 🤓 👻 👨‍💻 👀 🎃 🙈 😇 😨 🤝 ✍ 🤗 🫡 🎅 🎄 ☃ 💅 🤪 🗿 🆒 💘 🙉 🦄 😘 💊 🙊 😎 👾 🤷‍♂️ 🤷 🤷‍♀️ 😡
```

**🥃 no está.** Pese al nombre del bot, Telegram no admite ese emoji como reacción a
mensajes. La reacción más parecida disponible es 🍾.

## Desarrollo

```bash
uv sync --all-extras
uv run pytest
uv run ruff check .
uv run mypy
```

El proyecto se desarrolla con TDD y no se acepta un cambio con `ruff` o `mypy --strict` en
rojo. Ver [`CONTRIBUTING.md`](CONTRIBUTING.md) antes de mandar un cambio, especialmente si
toca la ruta que procesa mensajes de grupo.

## Licencia

AGPL-3.0-or-later. Ver [`LICENSE`](LICENSE). Si operas una instancia modificada de este bot
como servicio de red, la AGPL te obliga a publicar el código de esa versión modificada.
