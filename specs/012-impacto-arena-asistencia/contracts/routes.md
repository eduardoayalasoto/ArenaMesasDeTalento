# Contrato — Rutas (app `arena_impact`, montada en `impacto-arena/`)

Toda vista: `@login_required` + `@requires("<clave>")`; sin permiso → 403 (`errors/403.html`). Solo Talento recibe las claves.
Las respuestas de interacción son **parciales HTML** (htmx), nunca JSON. Cada POST valida con un Django Form y responde con toast.

| Nombre | Método y ruta | Permiso | Respuesta |
|---|---|---|---|
| `arena_impact:upload` | GET `impacto-arena/asistencia/` | `arena_attendance.manage` | página de carga + historial de cargas |
| `arena_impact:validate` | POST `…/asistencia/validar/` (multipart: 1–2 archivos `.md`) | manage | parcial `_validation_report` (serie, rango, sesiones, advertencias E3/E19/E21, errores por línea); **no guarda nada** si hay errores |
| `arena_impact:create_batch` | POST `…/asistencia/cargar/` | manage | crea `ImportBatch` (`VALIDATED`) y devuelve el parcial de progreso |
| `arena_impact:process` | POST `…/asistencia/procesar/<batch_id>/` | manage | procesa **un lote** y devuelve `_progress` (`hx-trigger="load delay:1s"` mientras falte); idempotente |
| `arena_impact:review` | GET `…/asistencia/revision/` | manage | pestañas Por asignar · Por confirmar · Sesiones por revisar |
| `arena_impact:review_name` | POST `…/revision/nombre/<record_id>/` | manage | confirma/corrige/descarta asignación; guarda `PersonAlias` |
| `arena_impact:review_notice` | POST `…/revision/aviso/<item_id>/` | manage | acepta/rechaza/edita aviso (+ `TeamAlias` si se resolvió un equipo) |
| `arena_impact:review_session` | POST `…/revision/sesion/<session_id>/` | manage | `HELD` / `CANCELLED` / reclasificar |
| `arena_impact:matrix` | GET `…/matriz/` (`?period=&department=&project=&q=&reason=&state=`) | `arena_attendance.view` | página; con `HX-Request` devuelve solo `_matrix_table` |
| `arena_impact:cell` | GET `…/matriz/celda/<user_id>/<session_id>/` | view | modal de detalle |
| `arena_impact:override` | POST `…/matriz/celda/<user_id>/<session_id>/ajuste/` | manage | guarda ajuste con motivo (obligatorio) y devuelve la celda |
| `arena_impact:export` | GET `…/matriz/exportar.csv` (mismos filtros) | view | CSV (UTF-8 con BOM, `;`/`,` según el resto de exportaciones) |
| `arena_impact:parameters` | GET/POST `…/parametros/` | manage | formulario por secciones; POST crea **versión nueva** |
| `arena_impact:parameters_preview` | POST `…/parametros/vista-previa/` | manage | parcial «cambian N celdas de M personas» (no escribe) |
| `arena_impact:use_suggestion` | POST `…/sugerencia/<user_id>/<period_id>/usar/` | manage | escribe `ArenaImpactScore` + nota y recalcula `FinalScore`; 409 si el periodo está CERRADO sin permiso de corrección |

Reglas comunes:
- Todos los filtros de la matriz son **GET** y reflejados en la URL (compartible). «Área» = `Department`; «Equipo» = `Project`.
- Archivo > 1 MB o más de 2 por petición → 400 con mensaje claro (el límite de Vercel es 4.5 MB).
- `process` es seguro de repetir: si el lote ya se procesó, devuelve el estado actual.
- Se registra cada acción de Talento en la bitácora (quién, qué, cuándo) vía historial.

**Registro de permisos** (`apps/access/registry.py`): módulo «Impacto Arena» agregado a `MODULES`.
- `arena_attendance.manage` — «Impacto Arena: cargar, revisar, ajustar y configurar asistencia» — rutas: `upload, validate, create_batch, process, review, review_name, review_notice, review_session, override, parameters, parameters_preview, use_suggestion`.
- `arena_attendance.view` — «Impacto Arena: ver matriz de asistencia» — rutas: `matrix, cell, export`.
- Matriz de semilla (Colab, Lead, Dir, Tal): `(N, N, N, T)` para ambas. Migración `0007_arena_attendance_grants`.
