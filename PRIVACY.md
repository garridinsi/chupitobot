# Privacidad

Este documento es a la vez la política de privacidad de la instancia pública de
ChupitoBot y la documentación técnica de qué guarda el bot, para quien quiera auditar el
código o self-hostear su propia instancia.

## Por qué el bot ve todos los mensajes

Para poder reaccionar a una palabra en cualquier mensaje del grupo, y no solo en los que le
mencionan, ChupitoBot necesita el *privacy mode* de Telegram desactivado
(`/setprivacy` → `Disable` en BotFather). Con eso desactivado, el proceso recibe el texto de
absolutamente todos los mensajes de los grupos donde está. Este documento explica qué hace
con ese texto: nada, salvo compararlo en memoria y descartarlo.

## Qué se guarda, y por qué

| Dato | Para qué | ¿Personal? |
|---|---|---|
| `chat_id` | Saber a qué grupo aplica cada regla | No |
| Título del grupo | Que el admin distinga sus grupos en el panel | No |
| `user_id` de administradores | Enseñarle a cada admin solo sus grupos, sin escanear todo el sistema | Sí, mínimo |
| Palabra, emoji, orden, tiempo de espera (cooldown) configurado | Es la configuración que el admin escribió | No |
| `hit_count` (contador por palabra) | El marcador agregado, `/marcador` | No |
| `user_hits` (contador por persona) | Ranking por persona, solo si el grupo lo activó | Sí |

Estas son las cuatro tablas del sistema (`src/chupitobot/db/models.py`): `groups`,
`group_admins`, `rules` y `user_hits`. No hay una quinta tabla de eventos.

## Qué vive solo en memoria, nunca en disco

Además de esas cuatro tablas hay un único estado que no pasa por la base de datos: el
control de cooldown (`src/chupitobot/matching/cooldown.py`), que evita que una misma
persona reciba reacciones sin parar por repetir la misma palabra. Guarda pares
`(id de la regla, user_id de quien escribió)` con una marca de tiempo de cuándo vuelve a
estar disponible esa combinación. Es efímero a propósito: vive en un diccionario en memoria
del proceso, nunca se escribe en la base de datos ni en ningún fichero, y desaparece por
completo al reiniciar el bot. No contiene nada del texto de los mensajes, solo el `user_id`
y el `id` de la regla que coincidió.

## Qué NO se guarda

- El texto de ningún mensaje. Se lee en memoria para compararlo contra las palabras
  configuradas, y se descarta.
- El identificador de ningún mensaje.
- Quién escribió qué, ni cuándo. No existe ninguna columna de marca de tiempo por mensaje:
  las únicas fechas que se guardan son `created_at` de una regla o un grupo, y `removed_at`
  cuando el bot sale de un grupo. Ninguna de las dos identifica un mensaje.
- Nada de esto llega tampoco a los logs del proceso.

## Cómo se garantiza

No es una declaración de intenciones: se impone en el código y se comprueba con tests.

1. **Filtro de logging.** `NoChatContentFilter`
   (`src/chupitobot/logging_safety.py`) descarta cualquier registro de log cuyo mensaje o
   argumentos contengan un objeto `Update` o `Message` de Telegram. Se añade a todo handler
   de logging que se cree en el proceso.
2. **Regla de estilo `G004` de ruff.** Prohíbe f-strings dentro de llamadas al logger en
   todo el proyecto, para que el texto que se registra llegue siempre como argumento
   inspeccionable en vez de como cadena ya formateada e invisible al filtro.
3. **Manejador de errores sin volcado de update.** `error_handler`
   (`src/chupitobot/logging_safety.py`) registra el tipo de excepción y, si es un error de
   la API de Telegram, su mensaje (redactado por Telegram, nunca contenido de usuario), pero
   nunca el `Update` que estaba procesando. Volcar el update entero en el log de error es la
   vía más común por la que el contenido de un chat acaba en disco en otros bots.
4. **Portero estático sobre el código fuente.**
   [`tests/handlers/test_no_se_registra_contenido.py`](tests/handlers/test_no_se_registra_contenido.py)
   analiza el árbol sintáctico de todo `src/chupitobot/handlers/` y falla si cualquier
   llamada a un logger recibe, en cualquier punto de la expresión, un nombre que huela a
   contenido de chat (`texto`, `mensaje`, `update`, `.text`, `.caption`...). No hace falta
   que el código se ejecute: basta con que exista.
5. **El test del secreto.**
   [`tests/handlers/test_group_privacidad.py`](tests/handlers/test_group_privacidad.py)
   envía un mensaje que contiene la cadena `SECRETO123`, procesa ese mensaje por la ruta
   real de handlers (incluido el caso en que el handler lanza una excepción), y comprueba
   que esa cadena no aparece en ningún registro de log **ni en ninguna columna de ninguna
   tabla de la base de datos**. Esta garantía no se da por buena por estar escrita: se
   verifica rompiendo el filtro a propósito y comprobando que el test se pone en rojo.

## Superadministrador de solo lectura

Quien opera la instancia puede configurar, con la variable de entorno `SUPER_ADMIN_IDS`
(vacía por defecto: la mayoría de instancias no tiene ninguno), uno o varios identificadores
de Telegram con acceso de **superadministrador**. Desde `/start`, esa persona ve **todos los
grupos** que el bot conoce, no solo aquellos de los que es administradora, con sus reglas,
contadores y ajustes actuales.

Es una ampliación de **lectura únicamente**: un superadministrador **no puede modificar
nada** de un grupo del que no es administrador de verdad. No puede añadir ni borrar palabras,
cambiar su emoji, reordenarlas, tocar ningún ajuste ni borrar los datos de ese grupo — cada
intento de escritura pasa por la misma comprobación en vivo contra Telegram
(`getChatMember`) que se le exige a cualquier otra persona, así que un `callback_data` de
escritura fabricado a mano se rechaza igual. En el panel se marca visualmente qué grupos ve
por ser superadministrador y se avisa de que esa vista es de solo lectura.

Cada vez que un superadministrador abre un grupo del que no es administrador, queda
registrado en el log del proceso (solo su identificador y el del grupo, nunca el título del
grupo ni contenido de ningún mensaje): es la contrapartida de ampliar quién puede leer la
configuración de un grupo sin ser su administrador.

En la práctica, esta figura no concede un poder nuevo: quien opera la instancia ya tiene
acceso completo a la base de datos por otras vías (por ejemplo, acceso SSH al servidor). Es
una interfaz cómoda desde Telegram para ver lo que de otro modo consultaría con SQL.

## Retención

Cuando el bot sale de un grupo (lo expulsan, o lo elimina un admin), se marca la fecha en
`removed_at` y a los **30 días** se borran todas las filas asociadas a ese grupo: reglas,
contadores y ranking. Ese periodo es configurable con `RETENTION_DAYS`; a `0` el borrado es
inmediato. Existe porque una expulsión accidental (o un rato de mantenimiento del grupo) no
debería destruir de golpe el marcador acumulado.

Un admin también puede borrar todos los datos de su grupo en cualquier momento desde el
panel (`Ajustes` → `Borrar todos los datos de este grupo`), sin esperar a que pase nada.

## `/marcador` por privado

`/marcador` funciona también fuera del grupo, por privado, para que quien quiera mirar el
marcador no tenga que ensuciar la conversación de los demás. La regla es sencilla y se
decide en código, en `handlers/scoreboard.py`: **nadie puede ver en privado nada que no
pudiera ver ya escribiendo `/marcador` en el grupo.**

- Solo se listan los grupos donde el bot está y la persona es miembro **ahora mismo**,
  comprobado en vivo contra Telegram (`getChatMember`), nunca contra una tabla propia: no
  existe una tabla de miembros corrientes, a diferencia de la de administradores. Si alguien
  se va de un grupo, ese grupo deja de aparecer en su lista la próxima vez que se comprueba.
  Telegram no permite preguntar "en qué grupos está esta persona", solo al revés, así que la
  lista sale de recorrer los grupos que el bot conoce uno por uno; si la consulta a Telegram
  falla para alguno, ese grupo no se lista (ante la duda, no se enseña).
- El top de personas se muestra en privado exactamente en las mismas condiciones que en el
  grupo: solo si ese grupo tiene el ranking por persona activado.
- Además del marcador, en privado se añade una línea con el recuento propio de quien
  pregunta ("has dicho *tal palabra* N veces"). Es dato suyo, así que se muestra tanto si el
  ranking del grupo está activado como si no — sale de `user_hits` únicamente si existe una
  fila para esa persona en ese grupo.
- No se amplía ninguna audiencia: solo cambia el sitio donde se lee.

La comprobación de pertenencia comparte la misma llamada a `get_chat_member` y la misma
caché con TTL que ya usaba la comprobación de administrador (`services/admins.py`), para no
repetir la misma consulta a Telegram en cada pulsación del panel.

## Ranking por persona

Desactivado por defecto. Un admin lo activa desde el panel de ajustes del grupo, y en ese
momento el bot lo anuncia en el propio grupo: a partir de ahí cuenta, por persona, cuántas
veces dice cada palabra. Cualquiera puede escribir `/olvidame` en el grupo para borrar su
propio recuento sin desactivar el ranking para los demás. Si el admin desactiva el ranking,
se borran de inmediato todas las filas de `user_hits` de ese grupo, no al cabo del periodo
de retención.

## Instancia pública

Este proyecto no ofrece una instancia pública abierta a cualquiera. Si te encuentras un
ChupitoBot funcionando en un grupo, lo opera quien lo haya desplegado, y es a esa persona a
quien corresponde cualquier pregunta sobre los datos de ese grupo.

Quien opere una instancia pública de este bot es responsable del tratamiento de los datos
de terceros descritos arriba: administración de la base de datos, backups, y atención a
solicitudes sobre esos datos (por ejemplo, borrado de un grupo entero a petición de su
administración).

## Self-hosting

Si te descargas el código o la imagen Docker y montas tu propia instancia, tú eres el
responsable de esa instancia: de dónde vive la base de datos, de sus copias de seguridad, y
de las obligaciones legales que te apliquen por los datos de las personas de tus grupos.
Este documento describe lo que el software hace por diseño; no sustituye el análisis legal
que corresponda a tu caso.
