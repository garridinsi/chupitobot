# ROADMAP — ChupitoBot

Una línea por petición, con fecha, lo que se pidió en palabras del solicitante, y estado.
Lo hecho no se borra: se mueve al historial.

## Pendiente

| Fecha | Petición (en sus palabras) | Estado | Notas / qué lo desbloquea |
|---|---|---|---|
| 2026-09-07 | Instancia pública operada por el autor, además del self-host | parcial | `PRIVACY.md` completo y sin huecos. Desplegado en un servidor propio y sirviendo ya a un grupo de terceros ("Grupo de ejemplo"), así que la responsabilidad operativa sobre datos ajenos YA aplica: quedan pendientes los backups periódicos del volumen. No se ofrece como instancia abierta a cualquiera. |
| 2026-09-07 | Seguimiento: clasificación de errores de reacción de Telegram | pendiente | El bot distingue "emoji prohibido aquí" de "mensaje saturado" por marcadores de texto, porque Telegram no publica códigos estables. Si aparece una redacción nueva de "emoji prohibido", la regla quedará activa y rota en silencio en vez de desactivarse. Vigilar los `logger.warning` de `_reaccion_rechazada` en producción y ampliar los marcadores. |

| 2026-09-07 | "no se publican los comandos disponibles (que deberán ser según el rol de usuario)" | hecho | `setMyCommands` con tres ámbitos: privado, miembros de grupo y administradores. En es y en. Verificado contra la API: `/config` solo lo ven los admins. La lista de admins repite los comandos comunes porque los ámbitos de Telegram NO se acumulan. |

| 2026-09-07 | "Se ha añadido el bot a un grupo grande. Considéralo productivo." | hecho | Desplegado en la VM de contenedores de un servidor propio (`/ruta/del/despliegue`), con los datos migrados sin pérdida: 2 grupos, 2 reglas, 2 admins, 2 filas de recuento. Verificado dentro del contenedor. |
| 2026-09-07 | "no me pierdas datos por el camino" | hecho | Copia con la API de backup de SQLite (no copia de fichero, que con WAL activo puede corromper). Tres copias antes de migrar. Se verificó el contenido DESPUÉS de arrancar, no antes: el primer intento arrancó con base vacía por el prefijo de proyecto que Compose añade a los volúmenes, y se recuperó. |
| 2026-09-07 | "podemos encolar las cosas y hacer un espaciado que haga que no salte el error" | hecho | `AIORateLimiter` de python-telegram-bot: encola y espacia respetando los límites reales de Telegram (30/s global, 20/min por grupo) y reintenta ante un 429. No sustituye al cooldown por regla: son dos mecanismos con propósitos distintos. |
| 2026-09-07 | "Ve subiendo a GitHub y vamos trabajando ahí... ya esto es serio" | hecho | Repositorio público `garridinsi/chupitobot`. Mismas reglas que `otro proyecto`: trabajo directo sobre `main`, commits `tipo(ámbito): descripción` en español, roadmap versionado. |
| 2026-09-07 | Cambiar el compose de producción para tirar de la imagen de GHCR | hecho | Hoy construye desde el código fuente copiado al servidor. Al publicar el tag v0.1.0, el workflow sube la imagen multiarquitectura y se sustituye `build:` por `image:`. |
| 2026-09-07 | Poner un cooldown en el grupo "Grupo de ejemplo" | hecho | Lo puso su creador (la administración del grupo) a 30s desde el panel, sin instrucciones — primera validación del panel con un admin ajeno al proyecto. Bajado después a 0 a petición del dueño, ya con el limitador de ritmo cubriendo los 429. |

| 2026-09-07 | "Lo de privacy no hará falta" | hecho | El hueco del responsable del tratamiento en PRIVACY.md se cierra sin inventar datos: se explica que no hay instancia pública abierta y que responde quien despliegue cada instancia. |

| 2026-09-07 | "que el mensaje de Only group admins can use /config no se muestre. Mucha gente le da al comando sin querer porque está en el chat" | hecho | Silencio total: quien no es admin toca /config y no pasa nada. Se borra la clave i18n que queda sin uso. |
| 2026-09-07 | "que el help te responda por privado si eres admin. Y en público algo que todo el mundo pueda leer" | hecho | Dos textos: el público sin mencionar /config (mencionarlo lo vuelve pulsable y reproduce el problema anterior) y el de admin por privado, con /config. |

| 2026-09-07 | "Lo del cooldown, que sea por usuario. Así se evita spam" | hecho | Cambiar la clave del cooldown de `rule_id` a `(rule_id, user_id)`: una persona repitiendo se frena, pero cinco personas distintas diciendo la palabra reaccionan las cinco. Diseño presentado, esperando visto bueno. |

| 2026-09-07 | Respaldos del volumen de producción | hecho | ChupitoBot entra en `/ruta/de/respaldos/run-backup.sh`, descubierto por `DATABASE_URL` y no por una lista a mano. Volcado con `iterdump()` en solo lectura (copiar el .db con WAL activo puede corromperlo). De paso: el validador acepta un mínimo de líneas propio, porque exigía 50 y rechazaba una base pequeña pero válida. 8 bases volcadas y validadas. |

| 2026-09-08 | "Aviso cuando el bot se cae" (de una lista de mejoras propuestas) | en curso | Hoy el healthcheck marca `unhealthy` y nadie se entera; Docker no reinicia por estar enfermo, solo por morir. Vigilante en el servidor que avise por Telegram al detectar la transición. |

| 2026-09-08 | "Configurar un user id de super admin, en mi instancia sería el mío" | hecho | `SUPER_ADMIN_IDS`, vacía por defecto. Alcance elegido: **solo lectura** — ve todos los grupos y su configuración, no puede editar ninguno. La verificación en vivo contra Telegram sigue gobernando TODA escritura, sin excepción para el superadministrador. Se registra cada acceso y se documenta en PRIVACY.md. |

| 2026-09-08 | "Que un usuario pueda pedirle al bot por privado estadísticas de los grupos de los que es miembro" | pendiente | `/marcador` en privado: lista los grupos donde es miembro (comprobado en vivo) y enseña lo mismo que enseñaría en el grupo, ni más ni menos. Más su propio recuento. |
| 2026-09-08 | "dame los changelog por Telegram solo a mí cada vez que despliegues" | en curso | **Fuera del repositorio**, por decisión del dueño: "eso no va al repo". Es ritual de despliegue nuestro, no funcionalidad del producto. Script en el servidor junto al compose, como el vigilante. Una sola vez por versión, con estado en fichero. |
| 2026-09-08 | Alertas de contenedores: desacopladas de ChupitoBot | hecho | El vigilante enviaba por el token de ChupitoBot y mezclaba proyectos. Ahora exige su propio bot; sin token configurado vigila pero solo escribe en su log, y lo dice en cada pasada. |

## Descartado

| Fecha | Qué | Por qué |
|---|---|---|
| 2026-09-07 | Marcador fijado en el grupo que se auto-edita | Riesgo de rate limit (20 msg/min por grupo) y exige que el bot sea admin con `can_pin_messages`. Se reconsidera si aparece la necesidad; el diseño lo admite añadiendo coalescencia de 30 s. |
| 2026-09-07 | Custom emoji como reacción | La API solo los permite si ya están en el mensaje o si el admin del grupo los autorizó. No hay forma de ofrecerlo de manera fiable. |
| 2026-09-07 | Soporte de Postgres en v1 | SQLite sobra para el volumen previsto. SQLAlchemy deja la puerta abierta sin reescritura. |
| 2026-09-07 | Estadísticas por día o semana | Exigirían un registro de eventos con marcas de tiempo: justo lo que el proyecto promete no tener. |

## Historial

| Fecha | Petición (en sus palabras) | Cierre | Commit / referencia |
|---|---|---|---|
| 2026-09-07 | "Bot de Telegram, se le añade a grupos y en base a palabras que ha fijado el admin, si un mensaje contiene esa palabra reacciona con un emoji, invitando a que otros reaccionen" | 2026-09-07 | Implementación completa de las 19 tareas del plan. Núcleo de la ruta caliente en `5f2b5c1` ("feat: ruta caliente que reacciona, cuenta y no deja rastro del texto"); en `HEAD` (`234ffe0`) la suite completa está en verde: 175 tests, `ruff check .` y `mypy --strict` limpios. |
| 2026-09-07 | "El control de la lista de palabras y reacciones lo tendrá el admin en un chat privado, con control de todos los grupos en los que es admin y ha añadido al bot" | 2026-09-07 | Panel inline por privado. `10af6d7` (vistas de lectura), `c1c6cc9` (alta, edición, borrado y reordenación de reglas), `b06d2e0` (ajustes: cooldown, idioma, ranking, borrado total). |
| 2026-09-07 | "Garantizaremos que el bot no guarda información de chats de ningún tipo, más allá de lo estrictamente necesario por el tiempo estrictamente necesario" | 2026-09-07 | `3c2c2de` (filtro de logging), `c5a7587` (endurecimiento del error_handler), `1379dd5` (portero estático AST sobre `handlers/`). Probado en `tests/handlers/test_group_privacidad.py` y `tests/handlers/test_no_se_registra_contenido.py`, ambos en verde en `234ffe0`. Documentado en detalle en `PRIVACY.md`. |
| 2026-09-07 | "Que se construya y se despliegue en imágenes docker que publicaremos en GitHub" | 2026-09-07 | `234ffe0` ("chore: imagen Docker multiarquitectura e integración continua"). Imagen `chupitobot:verify` construida localmente, 255 MB. Workflow `.github/workflows/release.yml` publica en GHCR al crear un tag; ese tag (`v0.1.0`) es un paso posterior a esta tarea de documentación, no ejecutado todavía. |
| 2026-09-07 | "Podrá ser self hosted" | 2026-09-07 | `c69758e` ("feat: retención, cableado de la aplicación y arranque"): `polling` por defecto + SQLite en volumen, sin dominio ni TLS necesarios. Instrucciones de `docker run` verificadas en `README.md`. |
| 2026-09-07 | "Cliente pide también que haya un contador que se actualice de las veces que sale la palabra en el grupo" | 2026-09-07 | `a8e8fac` (marcador agregado, `/marcador`), `b06d2e0` (ranking por persona opt-in con aviso en el grupo). |
| 2026-09-07 | Bot de pruebas @MiChupitoBot creado; token en `.env` (fuera del repo), privacy mode ya desactivado | 2026-09-07 | Verificado con `getMe`: `can_read_all_group_messages: true`. Sigue pendiente revocar ese token de pruebas antes de que cualquier instancia pública real toque a nadie. |
| 2026-09-07 | "Optimiza en tiempo también... entrega features por hitos, que podamos ir viéndolo" | 2026-09-07 | Los 5 hitos se cumplieron: H1 núcleo de matching, H2 el bot reacciona, H3 panel, H4 marcador, H5 publicado (Docker + CI + esta documentación, tarea 19 de 19). |
