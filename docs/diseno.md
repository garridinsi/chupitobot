# ChupitoBot — diseño

Fecha: 2026-09-07
Estado: aprobado
Repositorio: `github.com/garridinsi/chupitobot` — imagen `ghcr.io/garridinsi/chupitobot`
Licencia: AGPL-3.0

## 1. Qué es

Bot de Telegram que se añade a grupos. El admin del grupo fija una lista de palabras y, a
cada palabra, un emoji. Cuando alguien escribe un mensaje que contiene una de esas palabras,
el bot reacciona al mensaje con el emoji correspondiente, invitando al resto del grupo a
sumarse a la reacción. Además lleva la cuenta de cuántas veces ha salido cada palabra.

Toda la configuración se hace desde un chat privado con el bot, donde cada admin ve y
gobierna los grupos en los que es administrador y en los que está el bot.

El proyecto es open source y self-hostable: cada quien levanta su propia instancia.

## 2. Alcance

### Dentro de v1

- Reacción automática con un emoji a mensajes que contienen palabras configuradas.
- Panel de administración en chat privado, íntegramente con botones inline.
- Contador agregado de apariciones por palabra, consultable con `/marcador` en el grupo y
  visible en el panel del admin.
- Ranking por persona, **desactivado por defecto** y activable por el admin de cada grupo.
- Cooldown por regla para evitar el spam de reacciones.
- Español e inglés.
- Imagen Docker multi-arch publicada en GHCR; despliegue por polling o webhook.

### Fuera de v1 (decidido explícitamente, no olvidado)

- Marcador fijado que se auto-edita en el grupo. Descartado por riesgo de rate limit y por
  exigir permisos de admin al bot. Se reconsidera si aparece la necesidad.
- Comodines (`cerve*`) y frases de varias palabras como disparador. El matcher se diseña
  para admitirlos después sin reescritura.
- Custom emoji como reacción. La API solo los permite si ya están en el mensaje o si el
  admin del grupo los ha autorizado; no hay forma de ofrecerlo de manera fiable.
- Postgres. Se usa SQLAlchemy para no cerrarse la puerta, pero v1 soporta solo SQLite.
- Estadísticas temporales (por día, por semana). Requerirían un registro de eventos con
  marcas de tiempo, que es justo lo que este diseño se niega a tener.

## 3. Restricciones de la API de Telegram (verificadas, no supuestas)

Estas restricciones no son detalles de implementación: dictan el producto.

1. **Un bot puede poner una sola reacción por mensaje.** Fuente: `setMessageReaction`,
   "Currently, as non-premium users, bots can set up to one reaction per message".
   Consecuencia: si varias reglas casan con un mismo mensaje hay que elegir una, y el
   criterio de elección debe ser visible y controlable por el admin.
2. **Solo 73 emoji estándar están permitidos como reacción** (`telegram.constants.ReactionEmoji`).
   No incluye 🥃. Los disponibles con aire festivo son 🍾 🥴 😈 🤪 🍌 🌭 🍓 🎉 💯 🤣 ⚡ 🏆 🤡 👀.
   Un custom emoji solo vale si ya está en el mensaje o si el admin del grupo lo autorizó.
   Las reacciones de pago están prohibidas a los bots.
3. **Un grupo puede restringir su lista de reacciones permitidas** (`Chat.available_reactions`).
   Una regla perfectamente válida puede fallar en un grupo concreto.
4. **El privacy mode debe estar desactivado en BotFather.** Con privacy mode activo el bot
   solo recibe comandos, respuestas a sus mensajes y menciones. Sin desactivarlo el bot es
   ciego y no reacciona a nada. Va destacado en el README.
5. **Límites de envío:** 1 mensaje por segundo y chat, 20 por minuto en grupo, ~30 por
   segundo global. La documentación no aclara si ediciones y reacciones consumen la misma
   cuota; se asume que sí.
6. **Teclados inline:** máximo 100 botones, 8 por fila. Los 73 emoji caben en un único
   teclado de 10 filas sin paginar.

## 4. Decisiones de diseño

| # | Decisión | Por qué |
|---|---|---|
| D1 | Python 3.13 + python-telegram-bot | Ecosistema maduro para bots de Telegram y tipado estricto de extremo a extremo. El bot es I/O-bound y de bajo tráfico, así que el runtime no es el cuello de botella. |
| D2 | Un solo proceso; polling por defecto, webhook por env var | Polling hace que self-hostear sea `docker run` sin dominio ni TLS ni puertos. Webhook queda disponible para la instancia pública detrás del reverse proxy existente. |
| D3 | Solo SQLite en v1 | Escrituras escasas (config + contadores en lote). WAL aguanta miles de grupos. Self-host de un contenedor sin servicio de BD; backup = copiar un fichero. SQLAlchemy deja abierta la puerta a Postgres. |
| D4 | Panel solo con botones inline | Elegido a propósito. Nadie memoriza sintaxis y es imposible introducir un emoji inválido. |
| D5 | Match por palabra completa, insensible a mayúsculas y tildes | Predecible y con pocos falsos positivos. El admin que quiera el plural añade el plural. |
| D6 | `ñ` y `ç` se preservan al normalizar | NFKD descompone `ñ` en `n` + tilde combinante; quitar todos los diacríticos haría que `año` y `ano` fueran la misma palabra. |
| D7 | Empate: gana la regla de menor `position`; si está en cooldown, pasa a la siguiente | El admin controla el orden y lo ve. Pasar el turno evita que una regla popular silencie a las demás. |
| D8 | El contador cuenta apariciones, no reacciones | Se cuentan "las veces que sale la palabra". Con cooldown, reacciones y apariciones divergen. |
| D9 | Una edición cuenta solo si el mensaje original no había acertado | Escribir mal, corregir y que salte es legítimo; editar cincuenta veces para inflar el marcador no. Se recuerda en memoria (sin texto) qué mensajes ya contaron, 48 h, con tope. Tras un reinicio, un mensaje ya contado puede contar una vez más si se edita. Antes las ediciones se ignoraban del todo y la palabra añadida al editar nunca saltaba. |
| D10 | Sin tabla de eventos: el contador es una columna `INTEGER` | Un `UPDATE hit_count = hit_count + 1` es irreversible por construcción: de un 47 no se reconstruye ninguna conversación. Una tabla de eventos con autor y timestamp sería exactamente el registro de conversaciones que el proyecto promete no tener. |
| D11 | Ranking por persona opt-in y anunciado en el grupo al activarse | Es dato personal bajo RGPD. La transparencia no es opcional cuando se perfila a gente que no ha instalado nada. |
| D12 | Verificación de administrador en vivo antes de cada escritura | Fiarse de una lista guardada es cómo un ex-admin sigue mandando en el grupo tres meses después. |
| D13 | Los cooldowns viven solo en memoria | No son datos que merezcan disco. Reiniciar el bot los resetea; es irrelevante. |
| D14 | AGPL-3.0 | Impide que alguien coja el código, le quite el filtro de logs y lo ofrezca como servicio cerrado. Coherente con una promesa de privacidad auditable. |
| D15 | Los pies de foto y vídeo cuentan igual que el texto | Quien manda una foto con el pie "esto pide cerveza" espera la reacción. Es un filtro más, no una arquitectura más. Las ediciones siguen la regla D9. |

## 5. Arquitectura

Un proceso. Paquete `src/chupitobot/`:

```
config.py             Settings con pydantic-settings
logging_safety.py     Filtro de logging + error handler que no vuelca updates
db/models.py          Modelos SQLAlchemy (4 tablas)
db/session.py         Engine y sesiones async
matching/normalize.py Normalización de texto
matching/matcher.py   Índice invertido y resolución de reglas
services/rules.py     CRUD de reglas + caché en memoria por grupo
services/counters.py  Acumulador en RAM y volcado en lote
services/admins.py    Verificación de administrador con caché corta
handlers/group.py     Ruta caliente
handlers/admin/       Menús inline (ConversationHandler)
handlers/commands.py  /start /help /config /marcador /privacy /olvidame
i18n/                 es.json, en.json
```

`matching/`, `services/` y `db/` no importan nada de `telegram`. Toda la lógica de negocio
se testea sin simular la API, y los ficheros se mantienen pequeños y con una única
responsabilidad.

### Aislamiento de unidades

- **normalize**: entra `str`, sale lista de tokens normalizados. Sin estado, sin E/S.
- **matcher**: entra lista de tokens y el índice de un grupo, salen las reglas que casan
  ordenadas. Sin estado, sin E/S.
- **counters**: acumula en memoria e informa a la BD en lote. Su interfaz es
  `increment(rule_ids)`, `increment_user(user_id, rule_ids)`, `flush()`.
- **rules**: única puerta de entrada a la tabla `rules`; posee la caché y su invalidación.
- **admins**: única responsable de responder "¿es esta persona admin de este grupo ahora?".

## 6. Modelo de datos

Cuatro tablas. Ninguna contiene texto de mensajes, ni identificadores de mensajes, ni
marcas de tiempo por evento.

```sql
groups
  chat_id            INTEGER PRIMARY KEY
  title              TEXT        -- caché para el menú; se refresca, no se historifica
  language           TEXT        -- idioma del panel para este grupo
  ranking_enabled    BOOLEAN NOT NULL DEFAULT 0
  default_cooldown_s INTEGER NOT NULL DEFAULT 0
  removed_at         TIMESTAMP NULL  -- inicio del periodo de gracia
  created_at         TIMESTAMP NOT NULL

group_admins
  chat_id            INTEGER NOT NULL REFERENCES groups
  user_id            INTEGER NOT NULL
  verified_at        TIMESTAMP NOT NULL
  PRIMARY KEY (chat_id, user_id)

rules
  id                 INTEGER PRIMARY KEY
  chat_id            INTEGER NOT NULL REFERENCES groups
  phrase             TEXT NOT NULL   -- tal y como la escribió el admin
  phrase_norm        TEXT NOT NULL   -- normalizada; es la que se compara
  emoji              TEXT NOT NULL   -- uno de los 73 permitidos
  position           INTEGER NOT NULL
  cooldown_s         INTEGER NULL    -- NULL = hereda el del grupo
  enabled            BOOLEAN NOT NULL DEFAULT 1
  disabled_reason    TEXT NULL       -- p. ej. 'emoji_rechazado_por_el_grupo'
  hit_count          INTEGER NOT NULL DEFAULT 0
  created_at         TIMESTAMP NOT NULL
  UNIQUE (chat_id, phrase_norm)

user_hits            -- solo se escribe si groups.ranking_enabled
  chat_id            INTEGER NOT NULL
  user_id            INTEGER NOT NULL
  rule_id            INTEGER NOT NULL REFERENCES rules
  count              INTEGER NOT NULL DEFAULT 0
  PRIMARY KEY (chat_id, user_id, rule_id)
```

Borrados en cascada: al eliminar una regla desaparecen sus filas de `user_hits`; al
eliminar un grupo desaparecen sus reglas, sus admins y sus `user_hits`. No queda ninguna
fila huérfana que sobreviva a la decisión de borrar.

Migraciones con Alembic desde el primer día.

## 7. Flujos

### 7.1 Ruta caliente (mensaje de grupo)

```
mensaje de grupo, con texto, no de un bot
  ├─ chat_id no está en el conjunto de grupos configurados → return   (coste: un lookup)
  ├─ tokens = normalize(texto)
  ├─ casan = matcher.match(tokens, indice[chat_id])   → ordenadas por position
  ├─ si no casan → return
  ├─ counters.increment(casan)                        → RAM
  ├─ si ranking_enabled: counters.increment_user(user_id, casan)
  └─ primera regla de `casan` sin cooldown activo:
       set_message_reaction(chat_id, message_id, emoji)
       cooldown.mark(regla)
```

El texto entra en RAM, se normaliza, se compara y se descarta en la misma función. No se
guarda, no se reenvía, no se registra.

El índice es `dict[token, list[Rule]]` por grupo, así que el coste de procesar un mensaje
depende de su longitud, no del número de reglas del grupo: da igual que el admin tenga 5
palabras o 500. La inmensa mayoría de mensajes del sistema salen en la primera línea, con
el coste de una consulta a un conjunto en memoria.

### 7.2 Panel de administración (chat privado)

- `/start` en privado → lista de grupos donde la persona es admin. Para **construir la
  lista** se admite una caché de 60 s sobre `getChatMember`, porque es una lectura y el
  coste de un dato obsoleto durante un minuto es enseñar un grupo de más en un menú. Para
  **cualquier escritura** la caché se ignora y se consulta la API en el momento.
- Grupo elegido → lista paginada de reglas, cada una con su emoji y su `hit_count`.
- Botones: ➕ Añadir · ✏️ Editar · ❌ Borrar · ↕️ Reordenar · ⚙️ Ajustes · 🔄 Reiniciar contadores.
- Añadir: el bot pide la palabra (la persona la escribe), luego muestra el teclado con los
  73 emoji en un único mensaje. Sin paginación.
- Ajustes del grupo: cooldown por defecto, idioma, ranking por persona on/off, y **borrar
  todos los datos de este grupo** (botón de pánico).
- Antes de **cada** escritura se re-verifica que quien pulsa sigue siendo admin. Si ha
  dejado de serlo, se borra su fila de `group_admins` y se deniega la acción.

### 7.3 Descubrimiento y vinculación de grupos

- El bot se registra al ser añadido a un grupo (`my_chat_member`), y vincula a quien lo
  añadió si es admin.
- `/config` dentro del grupo, ejecutable solo por admins, vincula a quien lo lanza y le
  envía un deep link `t.me/<bot>?start=g<chat_id>` al privado.

Este mecanismo evita tener que recorrer todos los grupos del sistema con
`getChatAdministrators` para responder "¿cuáles son los míos?".

### 7.4 Marcador

- `/marcador` en el grupo: el bot responde con el recuento por palabra, ordenado de mayor a
  menor. Si el ranking por persona está activo, incluye además el top de personas.
- El panel del admin muestra los contadores siempre, junto a cada regla.
- No hay mensaje fijado que se auto-edite en v1.

### 7.5 Ranking por persona (opt-in)

- Al activarlo, el bot **publica un aviso en el grupo** explicando que a partir de ese
  momento se cuenta quién dice cada palabra, y cómo borrarse.
- Al desactivarlo, se borran de inmediato todas las filas de `user_hits` de ese grupo.
- `/olvidame` en el grupo borra las filas de quien lo ejecuta en ese grupo.

## 8. Privacidad

### Qué se guarda y por qué

| Dato | Necesario para | Personal |
|---|---|---|
| `chat_id` | Saber a qué grupo aplica cada regla | No |
| Título del grupo | Que el admin distinga sus grupos en el menú | No |
| `user_id` de admins | Listar tus grupos sin escanear todo el sistema | Sí, mínimo |
| Palabra, emoji, orden, cooldown | Es la configuración que el admin escribió | No |
| `hit_count` | El contador de apariciones | No |
| `user_hits` | Ranking, solo si el grupo lo activó | Sí |

Lo que **no** existe en ninguna parte: texto de mensajes, identificadores de mensajes,
quién escribió qué, ni cuándo.

### Cómo se defiende la promesa

Con el privacy mode desactivado el proceso recibe todos los mensajes del grupo. La
garantía de no persistencia no se sostiene sola: se impone en el borde y se prueba.

1. Un `logging.Filter` rechaza cualquier registro que contenga un objeto `Update` o
   `Message`.
2. Un `error_handler` de PTB que formatea la excepción **sin** volcar el update. El
   comportamiento habitual en muchos bots es exactamente el contrario, y es la vía más
   común por la que texto de chats acaba en disco.
3. Los loggers de `httpx` y `telegram` se fuerzan a WARNING.
4. **Un test envía un mensaje cuyo texto contiene `SECRETO123` y afirma que esa cadena no
   aparece en ningún registro de log.** El test debe ponerse rojo si alguien desactiva el
   filtro; se verifica rompiéndolo a propósito antes de darlo por bueno.

### Retención

Cuando el bot sale de un grupo (`my_chat_member` → `left` o `kicked`) se marca `removed_at`
y a los **30 días** se borran todas las filas de ese `chat_id`. El periodo de gracia es
configurable, y a 0 el borrado es inmediato. Existe porque una expulsión accidental no
debería destruir el marcador del grupo.

### Instancia pública

Quien opere una instancia pública es responsable del tratamiento de datos de terceros. Requisitos añadidos:

- Política de privacidad publicada y enlazada desde el README y desde `/privacy`.
- Comando `/privacy` que resume, en el idioma del usuario, qué se guarda y qué no.
- Botón de borrado total por grupo, y `/olvidame` por persona.
- Backups del fichero SQLite, dentro del sistema de respaldos que tenga quien opere la instancia.

## 9. Errores y límites

| Situación | Respuesta |
|---|---|
| 429 (rate limit) | Se descarta esa reacción y se registra. python-telegram-bot **no** reintenta solo: lanza `RetryAfter` y ya. Reintentar una reacción tarde no aporta nada y agrava el límite. |
| Emoji rechazado por el grupo (`available_reactions`) | Desactivar la regla, anotar `disabled_reason` y **avisar al admin por privado con el motivo**. Sin este aviso el admin solo ve un bot mudo. |
| Mensaje borrado o sin permisos | Ignorar en silencio |
| Bot expulsado del grupo | Marcar `removed_at`, vaciar cachés |
| Proceso muere entre volcados | Se pierden hasta 10 s de cuenta. Documentado; irrelevante para un contador de chupitos. |

## 10. Internacionalización

Español e inglés desde v1, con ficheros JSON y una función `t(key, lang)`. El panel privado usa el `language_code` de quien lo abre, con
inglés de reserva. Los mensajes dirigidos al grupo (`/marcador`, aviso de activación del
ranking) usan `groups.language`, que el admin fija en los ajustes, porque un grupo tiene un
idioma y sus miembros muchos. Hacerlo ahora es barato; retrofitarlo con doscientas cadenas repartidas
por el código, no.

## 11. Testing

- **Unitarios**: normalización (tildes, mayúsculas, `ñ`, `ç`, emoji dentro del texto,
  caracteres de ancho cero), matcher, orden de desempate, cooldown, acumulador de
  contadores, invalidación de caché.
- **Integración**: handlers con el `Bot` simulado y SQLite en memoria; alta y baja de
  reglas por el panel; verificación de admin revocada a mitad de flujo.
- **Privacidad**: el test de `SECRETO123` descrito en la sección 8.
- Sin llamadas reales a la API de Telegram en CI.
- Herramientas: pytest, pytest-asyncio, ruff, mypy.

## 12. Despliegue y distribución

- `Dockerfile` multi-stage con `uv` sobre `python:3.13-slim`, usuario no-root, healthcheck.
- GitHub Actions: ruff + mypy + pytest en cada PR; al publicar un tag, build multi-arch
  (`linux/amd64` y `linux/arm64`, para que corra en una Raspberry) y push a
  `ghcr.io/garridinsi/chupitobot`.
- `docker-compose.yml` de ejemplo: un servicio y un volumen.
- README con la advertencia destacada de desactivar el privacy mode en BotFather, la lista
  de variables de entorno y los 73 emoji admitidos.
- `docs/ROADMAP.md` vivo, actualizado en cuanto se pide algo.

## 13. Criterios de aceptación

1. Un admin añade el bot a un grupo, ejecuta `/config`, entra al privado, crea la regla
   `cerveza → 🍾` y el siguiente mensaje que diga "Cerveza" recibe la reacción 🍾.
2. "cervezas" **no** dispara la regla `cerveza`; "CERVEZA" y "cervezà" sí.
3. "año" no dispara una regla configurada como "ano".
4. Con dos reglas que casan en el mismo mensaje, reacciona la de menor posición; si esa
   está en cooldown, reacciona la siguiente; ambos contadores suben.
5. `/marcador` devuelve el recuento correcto tras N mensajes.
6. Al perder la condición de admin, el panel deniega la siguiente escritura.
7. El test de logging confirma que el texto de los mensajes no llega a ningún log, y falla
   si se desactiva el filtro.
8. Al activar el ranking, el bot lo anuncia en el grupo; al desactivarlo, `user_hits` de
   ese grupo queda vacío.
9. La imagen publicada arranca con solo `BOT_TOKEN` y un volumen.
