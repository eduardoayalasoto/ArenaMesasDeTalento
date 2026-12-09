# Implementation Plan: Impacto Arena por semestre — catálogo de reuniones y matriz de ponderación

**Branch**: `013-impacto-arena-esquema-reuniones` | **Date**: 2026-12-08 | **Spec**: [spec.md](spec.md)

**Input**: `specs/013-impacto-arena-esquema-reuniones/spec.md`. Diseño revisado por los agentes de backend y de frontend del harness (solo lectura) antes de escribir este plan.

## Summary

Se generaliza la spec 012 (una sola «Junta Semanal») a **N reuniones** con un **esquema de ponderación por semestre**
(matriz áreas × reuniones, cada fila = 100 %), un **catálogo de reuniones y eventos**, **prompts y cargas por reunión**,
un **listado maestro** con ajuste manual y **publicación masiva** hacia `ArenaImpactScore`, y **fecha de ingreso** como
límite de cuándo se espera a alguien (ya implementada: `User.hire_date`).

Enfoque técnico: **no se crea un segundo motor**. `MeetingSeries` pasa a ser la «Reunión» (se le agregan tipo,
fecha de evento, clave y reglas propias); `MeetingSession`, `AttendanceRecord`, `SessionOutcome`, `ImportBatch`,
justificaciones y Time Off se reutilizan tal cual. Se agregan cinco tablas: esquema, ponderaciones, calificación por reunión,
resultado de la persona y ajustes. El combinador es un servicio nuevo (`arena_impact_scheme.py`) que consume los
`SessionOutcome` ya calculados.

## Technical Context

**Language/Version**: Python 3.14 (venv del proyecto), Django 6
**Primary Dependencies**: Django, htmx, Alpine (solo estado local), daisyUI 5 + Tailwind v4 (CSS versionado), Lucide, openpyxl (ya en uso), simple-history
**Storage**: Neon Postgres, esquema `"talento-app"`; migraciones aditivas aplicadas a Neon (URL unpooled) antes del push
**Testing**: pytest contra Neon (`--reuse-db`, nunca en paralelo), pruebas compactas por escenario; CI corre la suite completa
**Target Platform**: Web (Vercel) — solo perfil Talento
**Project Type**: Web application monolítica Django (apps `arena_impact`, `core/services`, `evaluations`, `catalog`, `access`)
**Performance Goals**: listado maestro de ~90 personas × ≤ 6 reuniones en < 2 s; recálculo de un periodo abierto en < 30 s
**Constraints**: Vercel sin migraciones automáticas; `ArenaImpactScore.score` es `Decimal(3,2)`; escala 1–4; sin N+1 en el listado
**Scale/Scope**: ~90 personas, 5 áreas, 3 reuniones hoy (cualquier número después), 1 esquema por semestre, ~25 sesiones por reunión recurrente

## Constitution Check

*GATE: pasa antes de la investigación; se vuelve a evaluar tras el diseño (ver abajo).*

| Principio | Cumplimiento |
|---|---|
| I. Permisos = matriz de perfiles | Claves nuevas `arena_meetings.manage`, `arena_scheme.manage`, `arena_scores.view`, `arena_scores.adjust` en `registry.py`, `seed.py` y `legacy.py` (solo Talento); todas las vistas con `@login_required` + `@requires`; `test_access_coverage` en verde. Nada decide por rol. |
| II. Lógica en servicios | `apps/core/services/arena_impact_scheme.py` (combinador, validación, publicación) y `arena_impact_meetings.py` (catálogo, prompts); vistas delgadas con Django Forms; `transaction.atomic` en guardar esquema, ajuste y publicación. |
| III. Integridad de evaluaciones | El esquema se **congela** al cerrar el periodo (`FROZEN` + instantánea); corregir un periodo cerrado exige `period.closed.correct` con motivo; publicar no toca la ponderación de pilares (`FinalScore` ya guarda la aplicada). |
| IV. Diseño único | Componentes canónicos (`_drawer`, `_modal`, `_confirm`, `_row_action`, `_create_button`, `_badge`, `_callout`, `_form_field`); menú como datos en `navigation.py`; htmx con parciales, `hx-indicator` y toasts; sin `fetch` en Alpine; `frontend-auditor` antes del commit. |
| V. Pruebas con cada cambio | Archivo nuevo `apps/arena_impact/tests/test_scheme.py` por escenarios + ampliaciones de `test_views.py`/`test_engine.py`; corrida acotada ≤ 3 min. |
| VI. Datos de producción | Migraciones aditivas `0005` (esquema) y `0006` (datos), simulación con conteos antes/después, migrar Neon → desplegar → mover datos; solo el esquema `"talento-app"`. |
| VII. Español / código en inglés | UI y mensajes en español de México; modelos y funciones en inglés. |

**Re-evaluación tras el diseño**: sin violaciones; ninguna entrada en Complexity Tracking.

## Decisiones de diseño clave (detalle en [research.md](research.md))

1. **Reutilizar `MeetingSeries` como «Reunión»** (nombre de tabla intacto): agrega `kind` (recurrente/evento), `event_date`, `slug` (clave), `rules` (JSON con permanencia, umbral de falta, bandas y mínimos propios) y `owner` (responsable de la carga).
2. **Reglas globales + sobrescritura por reunión**: el `ImpactParameterSet` vigente sigue siendo la base; `rules` de la reunión lo sobrescribe campo por campo (`ap.for_meeting(meeting, day)`), salvo `justified_treatment` y `reasons`, que son globales. `fault_bands` se valida (máximos crecientes, 1–4, última `null`).
3. **Calificación por reunión = faltas con bandas**: `faltas = Σ (1 − crédito)` sobre las sesiones realizadas que cuentan; calificación = la de la primera banda cuyo máximo de faltas ≥ faltas (0 → 4, ≤ 1 → 3, ≤ 2 → 2, más → 1). Una justificada o vacaciones no cuenta; un parcial cuenta como media falta (regla `partial_credit` ya existente).
4. **Combinación**: promedio ponderado por la fila del área de la persona, solo reuniones con ponderación > 0 y datos; las restantes se renormalizan; sin datos → «Revisar». **Las ponderaciones solo se aplican aquí**: `expected_users` y `SessionOutcome` no filtran por ponderación (así un periodo sin esquema nunca borra resultados).
5. **Ajuste append-only** (`ImpactAdjustment`, sin campos mutables; deshacer = ajuste inverso con `reverts`): delta o valor fijo, motivo obligatorio, tope sobre el acumulado validado con `select_for_update`; final entre 1 y 4.
5b. **Un solo disparador de cálculo** `recompute(period)` en bloque (agregación + `bulk_create/bulk_update`), llamado al terminar carga, guardar esquema, editar reunión, cambiar override de celda y reaplicar Time Off; `FROZEN`/`LEGACY` son inmutables.
5c. **Eventos** (`kind=EVENT`): `start_time`/`end_time` pasan a nulos; `in_series`, `scheduled_minutes`, `reference_minutes` y `notice_valid` ramifican por tipo; bandas por defecto `[[0,4],[null,1]]`.
6. **Publicación masiva** por persona (atómica y con reporte de fallas) hacia `ArenaImpactScore` + `final_flow.recompute_final_score`, con vista previa; sustituye la línea automática de `notes` marcada `[IA-auto]…[/IA-auto]`; la captura manual de Evaluaciones queda de solo lectura para publicadas y `use_suggestion` se retira.
7. **Be Arena Online** = reunión de tipo evento con el **mismo parser** de asistencia de Teams (solo cambia el encabezado); no hay lector nuevo.
8. **Encabezado de archivo**: bullets nuevos `Reunión` y `Clave`; clave distinta a la elegida → error duro; sin clave → aviso y se usa la elegida.
9. **Migración en dos tiempos**: 0005 (esquema; `slug` en 3 pasos) y 0006 (solo siembra y copia `LEGACY` desde lo **publicado** en `ArenaImpactScore`); el periodo abierto se calcula después del despliegue con `manage.py impact_scheme_backfill --dry-run|--apply`, que nunca publica.
10. **Ciclo de periodos**: `close_and_open_next` clona el esquema al periodo siguiente y congela el cerrado (recalcula una vez) dentro del mismo `atomic`; el cierre cuenta resultados sin publicar o en «Revisar» como pendientes.
11. **Time Off transversal**: `apply_leaves` indexa por `session.id`, itera todas las reuniones activas y se reaplican todos los lotes tras cualquier carga.

## Project Structure

### Documentation (this feature)

```text
specs/013-impacto-arena-esquema-reuniones/
├── spec.md
├── plan.md              # Este archivo
├── research.md          # Fase 0: decisiones y alternativas
├── data-model.md        # Fase 1: entidades, relaciones, restricciones, migración
├── quickstart.md        # Fase 1: escenarios de validación (incluye archivos inventados de Be Arena Online)
├── contracts/
│   ├── routes.md        # Rutas, permisos y respuestas htmx
│   └── file-header.md   # Contrato del encabezado de los .md y de los prompts por reunión
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks (no lo crea este comando)
```

### Source Code (repository root)

```text
apps/
├── accounts/                      # hire_date (ya hecho: migración 0013)
├── access/                        # registry.py, seed.py, legacy.py: 4 claves nuevas
├── arena_impact/
│   ├── models.py                  # +campos en MeetingSeries; +ImpactScheme, SchemeWeight, MeetingScore, ImpactResult, ImpactAdjustment
│   ├── migrations/0005_scheme_schema.py, 0006_scheme_data.py
│   ├── forms.py                   # MeetingForm, SchemeForm (matriz), AdjustForm, PublishForm; UploadForm +meeting
│   ├── views.py                   # meetings_*, scheme_*, scores_*; upload/matrix reciben ?reunion=
│   ├── urls.py
│   ├── prompts/                   # plantillas: attendance_v2.md, justifications_v2.md con {{reunion}} {{clave}} {{chat}}
│   └── tests/test_scheme.py       # nuevo; + ampliaciones en test_views.py y test_engine.py
├── core/
│   ├── navigation.py              # 3 ítems nuevos (Esquema, Reuniones, Calificaciones)
│   └── services/
│       ├── arena_impact_meetings.py   # catálogo, prompts por reunión, validación de encabezado
│       ├── arena_impact_scheme.py     # matriz, validación 100 %, combinador, ajuste, publicación, congelado
│       ├── arena_attendance_engine.py # expected_users por reunión/área; faltas y bandas
│       ├── arena_attendance_params.py # for_meeting()
│       ├── arena_attendance_import.py # series ↔ meeting; validación de clave
│       ├── arena_attendance_parsers.py# lee Reunión/Clave del encabezado
│       └── arena_attendance_matrix.py # build(meeting=…)
└── evaluations/                   # arena_impact.html muestra la calificación publicada y enlaza al listado

templates/arena_impact/
├── scheme.html, _scheme_matrix.html, _scheme_preview.html           # Esquema de Impacto Arena
├── meetings.html, _meeting_row.html, _meeting_drawer_form.html      # Reuniones y eventos
├── scores.html, _scores_table.html, _score_drawer.html, _adjust_modal.html, _publish_modal.html  # Calificaciones (listado, drawer de desglose, modales de ajuste y de publicación)
├── upload.html, _validation_report.html, _prompts_box.html          # modificados (selector de reunión)
├── matrix.html, _matrix_table.html                                  # modificados (selector de reunión)
└── settings.html                                                    # quita lo que se muda al esquema
templates/help/_tab_impacto_arena.html                               # flujo por reunión, ajuste, calculada/ajuste/publicada
```

**Structure Decision**: monolito Django existente; todo en `apps/arena_impact` y servicios en `apps/core/services`, sin apps nuevas.

### Parámetros de control (los verifica `frontend-auditor` y la lista de tareas)

**Componentes reales a usar**: `_drawer`, `_modal`, `_confirm`, `_row_action(s)`, `_create_button`, `_icon_button`, `_badge`, `_callout`, `_form_field`, `_table`, `_empty_state`, `_spinner`, `_toast_container` (en `templates/components/`) y `_prompt_box`/`_step`/`_info_tip` (en `templates/help/` o `arena_impact/`). **No existen** `_tabs`, `_stat`, `_page_header`, `_filters`: las pestañas y filtros son daisyUI `tabs`/`join` inline como en `matrix.html`.

**Patrón por pantalla**: Reuniones y eventos = drawer `w-3/4 max-w-none` (Ver/Editar + activar/desactivar con `_confirm`, solo íconos `power`/`power-off`); Esquema = pantalla completa; Calificaciones = tabla + drawer de desglose + modal de ajuste + modal de publicación; Carga y Matriz = pantallas existentes con selector de reunión que conserva `?periodo=`.

**Todas las pantallas**: `@login_required` + `@requires`; acciones de fila solo ícono + tooltip + `aria-label`; «+ Nueva reunión» con `_create_button`; sin `fetch` en Alpine, `style=` inline, emojis, `confirm()` ni `alert()`; toda acción htmx con `hx-indicator` + `hx-disabled-elt` + `hx-sync` + toast; `renderIcons` tras cada swap; estados vacío/carga/error; tokens semánticos y contraste AA en `arena` y `business` (`text-base-content/75`, nunca `/60`); estados con ícono + texto, no solo color; objetivos táctiles ≥ 32 px; vocabulario «ponderación»; periodo cerrado = solo lectura visible (`{% callout "info" icon="lock" %}`) y 403 en servidor.

**Esquema**: inputs con `aria-label` «Ponderación de {reunión} en {área}», `min=0 max=100 step=0.01`; suma por fila con `aria-live="polite"` y mensaje con ícono; errores del servidor por fila con `role="alert"`; Guardar deshabilitado mientras haya filas ≠ 100; columna de área y encabezado sticky, `overflow-x-auto`, ancho mínimo por columna; reuniones desactivadas sin columna salvo que tengan ponderación (mostrar deshabilitada con aviso); aviso de cambios sin guardar; fila nueva en 0 %.

**Calificaciones**: columnas Persona (sticky), Área, una por reunión con ponderación > 0, Calculada, Ajuste (con signo + `pencil-line` + motivo en tooltip), Publicada (`circle-check`) / «Sin publicar» / «Desfasada», Estado («Revisar» = `triangle-alert` + texto + motivo en tooltip) y acciones `eye`/`pencil-line`; `{% info_tip %}` junto a Calculada/Ajuste/Publicada; exportar CSV en el encabezado.

**Menú**: ítems con permiso y `also_active` para subpantallas (`meeting_new/edit`, `score_detail/adjust`, `scores_publish`, `scheme_preview`, `arena_impact:review`); íconos `sliders-horizontal`, `calendar-days`, `list-ordered`; renombrar el grupo «Impacto Arena» de Mesa de Talento a **«Asistencia»** para no tener cuatro entradas casi iguales (la de Comité «Impacto Arena» se conserva); migas automáticas por `build_nav`.

## Riesgos y mitigación

| Riesgo | Mitigación |
|---|---|
| El cálculo de la Junta Semanal cambia de «tasa» a «faltas con bandas» en periodos abiertos | Decisión del dueño (D7); los periodos cerrados quedan congelados como `LEGACY`; la vista previa de publicación muestra calculada vs publicada antes de escribir. |
| El motor asume una sola reunión (`ap.current()`, `expected_users`, `AttendanceScore`, `matrix.build`) | Se parametriza por reunión; `AttendanceScore` se conserva un release como respaldo (deprecado). `matrix._users` usa `period.start_date`: el listado maestro usa `hire_date ≤ period.end_date`. |
| Escritura en periodo cerrado (`set_override`, `_finish`) | Todo escritor del combinador consulta `scheme.status`; `FROZEN`/`LEGACY` se rehúsan con prueba. |
| N+1 del recálculo (`recompute_scores` por persona, celdas por sesión) | Agregación en bloque + `bulk_*`; prueba `assertNumQueries` en el listado y en `recompute`. |
| `Justification.row_hash` único global | El hash incluye el slug de la reunión (lotes nuevos). |
| Persona con cambio de área a mitad de semestre | Se usa su área vigente y se marca en el listado; documentado como supuesto. |
| Evento en el borde de dos periodos | La sesión toma el periodo por fecha, como hoy; documentado. |
| Cambiar el esquema con datos cargados recalcula notas | Confirmación con conteo de cambios; solo periodos abiertos. |
| Vercel no migra | Orden migrar Neon → desplegar → mover datos; migración de datos idempotente con simulación. |
| Time Off ligado a la serie (`ImportBatch.series`) | El Time Off es una reunión «transversal»: se aplica a todas las reuniones activas del periodo (tarea explícita + prueba). |

## Complexity Tracking

Sin violaciones de la constitución; no aplica.
