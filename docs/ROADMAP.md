# ROADMAP — ChupitoBot

Una línea por petición, con fecha, lo que se pidió en palabras del solicitante, y estado.
Lo hecho no se borra: se mueve al historial.

## Pendiente

| Fecha | Petición (en sus palabras) | Estado | Notas / qué lo desbloquea |
|---|---|---|---|
| 2026-09-07 | "Bot de Telegram, se le añade a grupos y en base a palabras que ha fijado el admin, si un mensaje contiene esa palabra reacciona con un emoji, invitando a que otros reaccionen" | en curso | Spec y plan de 19 tareas escritos (`docs/diseno.md`). Falta ejecutarlo. |
| 2026-09-07 | "El control de la lista de palabras y reacciones lo tendrá el admin en un chat privado, con control de todos los grupos en los que es admin y ha añadido al bot" | en curso | Panel inline. Cubierto por §7.2 del spec. |
| 2026-09-07 | "Garantizaremos que el bot no guarda información de chats de ningún tipo, más allá de lo estrictamente necesario por el tiempo estrictamente necesario" | en curso | §8 del spec. La prueba es el test `SECRETO123`; no se da por hecho hasta que falle al romper el filtro a propósito. |
| 2026-09-07 | "Que se construya y se despliegue en imágenes docker que publicaremos en GitHub" | pendiente | GHCR multi-arch. §12 del spec. |
| 2026-09-07 | "Podrá ser self hosted" | pendiente | Polling por defecto + SQLite: `docker run` sin dominio ni TLS. |
| 2026-09-07 | "Cliente pide también que haya un contador que se actualice de las veces que sale la palabra en el grupo" | en curso | Agregado por regla siempre; ranking por persona opt-in por grupo. Visible con `/marcador` y en el panel. §6, §7.4, §7.5. |
| 2026-09-07 | Bot de pruebas @MiChupitoBot creado; token en `.env` (fuera del repo), privacy mode ya desactivado | hecho | Verificado con `getMe`: `can_read_all_group_messages: true`. Revocar el token antes de que la instancia pública toque a nadie real. |
| 2026-09-07 | Instancia pública operada por el autor, además del self-host | pendiente | Implica política de privacidad publicada, `/privacy`, backups y responsabilidad sobre datos de terceros. §8. |

## Descartado

| Fecha | Qué | Por qué |
|---|---|---|
| 2026-09-07 | Marcador fijado en el grupo que se auto-edita | Riesgo de rate limit (20 msg/min por grupo) y exige que el bot sea admin con `can_pin_messages`. Se reconsidera si aparece la necesidad; el diseño lo admite añadiendo coalescencia de 30 s. |
| 2026-09-07 | Custom emoji como reacción | La API solo los permite si ya están en el mensaje o si el admin del grupo los autorizó. No hay forma de ofrecerlo de manera fiable. |
| 2026-09-07 | Soporte de Postgres en v1 | SQLite sobra para el volumen previsto. SQLAlchemy deja la puerta abierta sin reescritura. |
| 2026-09-07 | Estadísticas por día o semana | Exigirían un registro de eventos con marcas de tiempo: justo lo que el proyecto promete no tener. |

## Historial

_(vacío)_
