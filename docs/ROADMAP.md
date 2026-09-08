# ROADMAP

Qué hace ChupitoBot, qué falta y qué se descartó a propósito. Lo descartado no se borra:
saber por qué se dijo que no evita reproponerlo dentro de tres meses.

Este fichero habla del **producto**. Las decisiones operativas de cada instancia (dónde se
despliega, qué grupos la usan) son de quien la opera y no viven aquí.

## Hecho

| Qué | Notas |
|---|---|
| Reacción con emoji a palabras configuradas | Palabra completa, sin distinguir mayúsculas ni tildes. `ñ` y `ç` se conservan: quitar todos los diacríticos haría que `año` y `ano` fueran la misma palabra. |
| Panel de administración en chat privado | Solo botones. Cada escritura re-verifica en vivo contra Telegram que quien pulsa sigue siendo administrador. |
| Contador por palabra | Una columna `INTEGER`, sin tabla de eventos: de un 47 no se reconstruye ninguna conversación. |
| Ranking por persona, opcional | Desactivado por defecto. Al activarlo el bot lo anuncia en el grupo; al desactivarlo se borran sus datos. `/olvidame` para borrarse. |
| `/marcador` bajo demanda | Sin mensaje fijado que se auto-edite: con 20 mensajes por minuto de tope, eso genera errores 429. |
| Cooldown por persona | Frena a quien repite, no al grupo. El spam es una persona insistiendo, no un grupo animado. |
| Limitador de ritmo | Encola y espacia las llamadas para respetar los límites de Telegram, con reintentos. No sustituye al cooldown: son problemas distintos. |
| Menú de comandos por rol | Ámbitos de Telegram: privado, miembros de grupo y administradores. La lista de administradores repite los comunes porque los ámbitos **no se acumulan**. |
| Superadministrador de solo lectura | `SUPER_ADMIN_IDS`, vacía por defecto. Ve todos los grupos, no puede editar ninguno. |
| Estadísticas por privado | `/marcador` en el chat privado lista los grupos de los que eres miembro. Enseña lo mismo que enseñaría en el grupo, ni más ni menos, para no ampliar la audiencia de nada. |
| Español e inglés | Con test de paridad de claves: una cadena sin traducir es un fallo de CI, no un descubrimiento en producción. |
| Imagen Docker multiarquitectura | amd64 y arm64, publicada en GHCR. Healthcheck que distingue "vivo" de "vivo y sordo". |

## Pendiente

| Qué | Por qué aún no |
|---|---|
| Vigilar redacciones nuevas de error al reaccionar | El bot distingue "emoji prohibido aquí" de "mensaje saturado" por marcadores de texto, porque Telegram no publica códigos estables. Si aparece una redacción nueva, la regla quedará activa y rota en silencio. Hay que vigilar los avisos en producción y ampliar los marcadores. |
| Caducar los recuentos por persona | `user_hits` crece indefinidamente. Minimización de datos: convendría caducarlos tras unos meses sin actividad. |

## Descartado, y por qué

| Qué | Motivo |
|---|---|
| Marcador fijado que se auto-actualiza | 20 mensajes por minuto y grupo: un marcador que se re-edita en cada acierto genera errores 429. Se reconsidera con coalescencia. |
| Custom emoji como reacción | La API solo los permite si ya están en el mensaje o si la administración del grupo los autorizó. No hay forma de ofrecerlo de manera fiable. |
| Estadísticas por día o semana | Exigirían marcas de tiempo por aparición: justo la tabla de eventos que el proyecto promete no tener. |
| Sugerir palabras automáticamente | Para saber qué palabras se repiten habría que contar las que nadie ha configurado, o sea analizar y guardar el contenido de las conversaciones. Rompe la promesa entera. |
| Postgres | SQLite en WAL sobra para el volumen previsto. SQLAlchemy deja la puerta abierta sin reescritura. |
