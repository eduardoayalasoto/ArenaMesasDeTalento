# Data Model — Spec 013 (v2, tras la auditoría backend/frontend/consistencia)

Todo en `apps/arena_impact/models.py`, esquema `"talento-app"`. Migración `0005` (esquema, aditiva, con `Historical*` de los modelos con historial) y `0006` (solo siembra y copia, sin servicios de cálculo; con `reverse_code`).

## Principios de control (obligatorios)
1. **Las ponderaciones solo se aplican en el combinador.** `expected_users` y `SessionOutcome` se calculan para toda persona esperada por fechas (ingreso/baja); el 0 % de un área solo hace que esa reunión **no pese** y que la matriz de asistencia la muestre como «No aplica». Así un periodo sin esquema nunca borra resultados.
2. **Sin esquema ACTIVE el cálculo devuelve «Revisar», jamás vacío.**
3. **`FROZEN` y `LEGACY` son inmutables**: todo escritor de `MeetingScore`/`ImpactResult` lee `scheme.status` y rehúsa escribir (aserción en `arena_impact_scheme`).
4. **Un solo disparador de cálculo**: `arena_impact_scheme.recompute(period)` (bulk, ver abajo), llamado por: fin de una carga, guardar esquema, editar reunión, cambio de override de celda y reaplicación de Time Off.

## Cambios a tablas existentes

### `MeetingSeries` (UI: «Reunión»)
| Campo | Tipo | Notas |
|---|---|---|
| `kind` | `SERIES`/`EVENT`, default `SERIES` | recurrente o evento puntual |
| `slug` | SlugField | **3 pasos**: añadir nullable → `RunPython` asigna `junta-semanal` a la existente → `AlterField` único. Slugs sembrados: `junta-semanal`, `be-arena-online`, `junta-cd` |
| `event_dates` | JSONField (lista de fechas ISO), default `[]` | solo eventos; **uno o varios días** (un evento puede tener varias sesiones/reconexiones) |
| `rules` | JSONField, default `{}` | sobrescribe: `present_threshold_pct`, `absent_threshold_pct`, `partial_credit`, `min_session_min`, `min_attendees`, `fault_bands`. **No** sobrescribe `justified_treatment` ni `reasons` (son globales) |
| `owner` | FK `User`, null, `SET_NULL` | responsable de la carga; **solo informativo** (el permiso de cargar sigue siendo `arena_attendance.manage`) |
| `is_active` | Boolean, default True | |
| `start_time`, `end_time` | **`AlterField` a `null=True`** | eventos no tienen horario fijo |

Ajustes de motor por `kind` (obligatorios, con pruebas): `scheduled_minutes`, `tolerance_min`, `in_series`/`_session_state`, `reference_minutes` y `notice_valid` ramifican: para `EVENT` la sesión es válida si su fecha ∈ `event_dates`; la referencia por defecto es `max_presence`; el plazo de aviso usa el inicio del día cuando no hay `start_time`.

Validación (form + servicio): `SERIES` exige `weekdays`, `start_time`, `end_time`; `EVENT` exige ≥ 1 fecha. `fault_bands` válido = máximos crecientes, calificaciones 1–4 y última banda con máximo `null`.

### `Justification.row_hash`
Se incluye el `slug` de la reunión en el hash para que el mismo aviso en dos reuniones el mismo día no se deduplique en silencio. Aplica a lotes nuevos; los hashes existentes no se tocan.

### `User` (ya hecho)
`hire_date` (null), migración `accounts.0013`. La baja es `inactive_since`.

## Entidades nuevas

### `ImpactScheme`
`period` (OneToOne `catalog.EvaluationPeriod`), `status` (`DRAFT`/`ACTIVE`/`FROZEN`), `note`, `adjust_cap` (Decimal(3,2), default 1.00, aplica al **ajuste acumulado** `|final − calculada|`), `frozen_snapshot` (JSON, null), `cloned_from` (FK a sí mismo, null), `created_by`, `updated_at`. Historial.
- Se crea y se clona **dentro del mismo `atomic` de `close_and_open_next`** para el periodo Planeado/Abierto siguiente; también al abrir un periodo sin esquema (`DRAFT` vacío → la matriz propone 0 % y avisa).
- Al cerrar el periodo: se recalcula una vez y pasa a `FROZEN` con instantánea (pesos, reglas de reuniones, versión de parámetros) en el mismo `atomic`.

### `SchemeWeight`
`scheme`, `department` (FK `catalog.Department`), `meeting` (FK `MeetingSeries`), `weight_pct` (Decimal(5,2)). **Único** `(scheme, department, meeting)`; `CheckConstraint(0 ≤ weight_pct ≤ 100)`. Historial.
- **Invariante**: por `(scheme, department)` la suma sobre reuniones activas con fila = **100.00 exactos**. La pantalla muestra el residuo (p. ej. «faltan 0.01») y ofrece «Repartir el residuo en la mayor»; no hay tolerancia silenciosa. El servidor revalida con `select_for_update` sobre `ImpactScheme`.
- **Desactivar una reunión** (`meeting_toggle`) se bloquea si tiene peso > 0 en algún esquema `ACTIVE`; el mensaje indica las áreas a reajustar.

### `MeetingScore`
`period`, `meeting`, `user`, `score` (Decimal(3,2), null), `status` (`OK`/`NO_DATA`/`NOT_APPLICABLE`/`LEGACY`), `faults` (Decimal(4,2)), `sessions_counted` (int), `explanation` (JSON), `params_version` (FK, null), `computed_at`. **Único** `(period, meeting, user)`. Sin historial (se recalcula; la bitácora está en `ImpactResult`).
- `NOT_APPLICABLE`: la reunión pesa 0 % para el área de la persona.
- `NO_DATA`: `sessions_counted = 0` (incluye «todo justificado con tratamiento neutral»); **nunca** se traduce a 0 faltas = 4.

### `ImpactResult`
`period`, `user`, `department` (FK, instantánea del **área usada** al calcular; se reescribe en cada recálculo), `calculated` (Decimal(3,2), null), `final_score` (Decimal(3,2), null; lo calcula el servicio), `published_score` (null), `published_at`, `published_by`, `status` (`OK`/`REVIEW`/`NO_DATA`/`LEGACY`), `review_reasons` (JSON: `baja`, `sin_datos`, `sin_area`, `sin_esquema`, `cambio_de_area`), `reviewed_by`, `reviewed_at`, `breakdown` (JSON con pesos renormalizados), `stale` (Boolean: `published_score != final_score`). **Único** `(period, user)`. Historial.
- `REVIEW` sale a `OK` cuando Talento lo marca revisado (`reviewed_by/at`); mientras tanto no se publica salvo confirmación explícita por persona.

### `ImpactAdjustment` (append-only, sin campos mutables)
`result`, `mode` (`DELTA`/`FIXED`), `value` (Decimal), `reason` (obligatorio), `actor`, `created_at`, `reverts` (FK a sí mismo, null: un ajuste que anula a otro).
- Orden: se aplican por `created_at`; un `FIXED` fija el valor y los `DELTA` posteriores suman sobre él; un ajuste con `reverts` anula al referido.
- El servidor valida el **acumulado** con `select_for_update` sobre `ImpactResult`: `|final − calculada| ≤ adjust_cap`, `1 ≤ final ≤ 4`.
- Persona sin `calculated`: solo se admite `FIXED`, con motivo; queda `REVIEW`.

## Relaciones

```
EvaluationPeriod 1─1 ImpactScheme 1─* SchemeWeight *─1 MeetingSeries
                              └─ Department ─┘
EvaluationPeriod 1─* MeetingScore *─1 MeetingSeries ; *─1 User
EvaluationPeriod 1─* ImpactResult *─1 User ; 1─* ImpactAdjustment
ImpactResult ──publica──▶ evaluations.ArenaImpactScore (user, period) ──▶ FinalScore
```

## Cálculo (servicio `recompute(period)`)
1. Sin esquema `ACTIVE`/`DRAFT` válido → todas las personas `REVIEW(sin_esquema)`; no se borra nada.
2. **Agregación en bloque**: un query de `SessionOutcome` del periodo (`select_related`), agrupado en memoria por reunión/persona; `bulk_create`/`bulk_update` de `MeetingScore` e `ImpactResult` (sin N+1).
3. Ventana por persona: `max(inicio periodo, hire_date)` a `min(fin periodo, inactive_since)`. La matriz de asistencia y el listado usan `hire_date ≤ period.end_date` (no `period.start_date`).
4. Faltas = Σ(1 − crédito) de sesiones `HELD` con `counts=True`; bandas por `fault_bands` (reuniones recurrentes: `[[0,4],[1,3],[2,2],[null,1]]`; **eventos: `[[0,4],[null,1]]`**); una falta de 0.5 cae en la primera banda con máximo ≥ 0.5.
5. Combinar: `Σ(w·s)/Σ(w)` sobre reuniones con `w > 0` y `status=OK`; redondeo `ROUND_HALF_UP` a 2 decimales; sin ninguna → `NO_DATA`.
6. Persona sin `User.area` (Posición) o sin departamento → `REVIEW(sin_area)`.

## Publicación
- Una `transaction.atomic` **por persona** con `select_for_update` sobre `ArenaImpactScore`; reporte de éxitos y fallas.
- La línea automática de `notes` lleva marcador `[IA-auto]…[/IA-auto]` y se **sustituye**, sin pisar texto libre.
- Si `calculated`/`final` cambian después, `stale=True` («Desfasada»).
- `evaluations/views.py` (captura manual de Impacto Arena) queda **de solo lectura** para filas con resultado publicado por esta spec; `arena_impact:use_suggestion` se retira (la ruta redirige al listado) para que exista un solo camino de escritura.
- Cerrar el periodo con resultados sin publicar o en `REVIEW` aparece en el conteo de pendientes de la confirmación de cierre (`pending_activity_counts`); publicar en periodo cerrado exige `period.closed.correct` y motivo.

## Estados
- `ImpactScheme`: `DRAFT` → `ACTIVE` (guardado válido) → `FROZEN` (cierre; solo lectura).
- `ImpactResult.status`: `OK`, `REVIEW`, `NO_DATA`, `LEGACY`.

## Migración
**0005 (esquema)**: campos nuevos con defaults seguros, `slug` en 3 pasos, `start_time/end_time` nullable, tablas nuevas y `Historical*`. Con el código viejo corriendo sobre tablas nuevas nada se rompe (columnas ignoradas). Orden: **migrar Neon → desplegar → comando de datos**.

**0006 (datos, solo siembra/copia, idempotente, `reverse_code` acotado)**:
1. Serie actual → `kind=SERIES`, `slug=junta-semanal`; crear «Be Arena Online» (`EVENT`, `be-arena-online`) y «Junta de Ciencia de Datos» (`junta-cd`, `SERIES`, **inactiva** hasta que Talento le fije horario).
2. Un `ImpactScheme` por periodo con sesiones o `ArenaImpactScore`: Junta Semanal = 100 % para todos los departamentos; periodos cerrados `FROZEN`, el abierto `ACTIVE`.
3. Copiar a `MeetingScore`/`ImpactResult` con `status=LEGACY` los **periodos cerrados**, tomando `calculated/published` de **`ArenaImpactScore`** (lo realmente publicado), no de `AttendanceScore.suggested_score`.

**Comando de datos post-despliegue** (`manage.py impact_scheme_backfill --dry-run|--apply`): calcula el periodo abierto con el método nuevo y escribe `MeetingScore`/`ImpactResult`; **no publica**; la calificación publicada hoy no cambia hasta que Talento publique con la vista previa. Conteos antes/después se registran en `docs/CONTEXTO_Sistema.md`.

## Permisos nuevos (`registry.py` / `seed.py` / `legacy.py`, patrón `(N, N, N, T)`)
`arena_meetings.manage`, `arena_scheme.manage`, `arena_scores.view`, `arena_scores.adjust`. Rutas en el registro: incluir `meeting_prompts` (bajo `arena_attendance.manage`), `scores_export` (bajo `arena_scores.view`) y el mapeo/retiro de `use_suggestion`.

## Time Off transversal
`apply_leaves` indexa sesiones por `session.id` (no por fecha), itera todas las reuniones activas y el lote `TIME_OFF` queda atado a «Junta Semanal» solo por la FK obligatoria; tras **cualquier** carga de asistencia se reaplican todos los lotes `TIME_OFF` y se dispara `recompute(period)`.
