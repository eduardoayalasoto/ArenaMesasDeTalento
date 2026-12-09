# Tasks: Impacto Arena por semestre — catálogo de reuniones y matriz de ponderación

**Input**: `specs/013-impacto-arena-esquema-reuniones/` (spec, plan, research, data-model, contracts, quickstart)
**Pruebas**: obligatorias (constitución V): compactas por escenario, contra Neon con `--reuse-db`, una corrida ≤ 3 min.
**Orden de entrega (constitución VI)**: migrar Neon (URL unpooled) → desplegar → comando de datos (`--dry-run` y luego `--apply`).
**Formato**: `[ID] [P?] [Story] descripción con ruta`. `[P]` = paralelizable (archivos distintos).

## Phase 1: Setup y permisos

- [ ] T001 Agregar las claves `arena_meetings.manage`, `arena_scheme.manage`, `arena_scores.view`, `arena_scores.adjust` en `apps/access/registry.py` (con rutas `meetings`, `meeting_*`, `meeting_prompts`, `scheme*`, `scores`, `scores_export`, `score_*`, `scores_publish`), `apps/access/seed.py` y `apps/access/legacy.py` con patrón `(N, N, N, T)`; mapear/retirar `arena_impact:use_suggestion`
- [ ] T002 [P] Menú como datos en `apps/core/navigation.py`: «Esquema de Impacto Arena» (`sliders-horizontal`) y «Reuniones y eventos» (`calendar-days`) en Modelo de evaluación; «Calificaciones de Impacto Arena» (`list-ordered`) primero en el grupo renombrado «Asistencia»; `also_active` para `meeting_new/edit`, `score_detail/adjust`, `scores_publish`, `scheme_preview`, `arena_impact:review`

## Phase 2: Fundamentos (bloquea todas las historias)

- [ ] T003 Migración `apps/arena_impact/migrations/0005_scheme_schema.py` y `models.py`: `MeetingSeries` (+`kind`, `slug` en 3 pasos, `event_dates`, `rules`, `owner`, `is_active`; `start_time/end_time` nullable), `ImpactScheme`, `SchemeWeight` (CheckConstraint 0–100, único), `MeetingScore`, `ImpactResult`, `ImpactAdjustment` (`reverts`), tablas `Historical*`
- [ ] T004 `apps/core/services/arena_attendance_params.py`: `for_meeting(meeting, day)` (sobrescribe solo los campos permitidos; `justified_treatment` y `reasons` siguen globales) y validación de `fault_bands` (máximos crecientes, 1–4, última `null`)
- [ ] T005 `apps/core/services/arena_attendance_engine.py`: ramificar por `kind` en `scheduled_minutes`, `tolerance_min`, `in_series`, `reference_minutes`, `notice_valid` (evento: fecha ∈ `event_dates`, referencia `max_presence`, plazo desde el inicio del día); `expected_users` NO filtra por ponderación
- [ ] T006 Servicio `apps/core/services/arena_impact_scheme.py` (esqueleto): `recompute(period)` en bloque, guardas `FROZEN/LEGACY` inmutables, `get_or_clone_scheme`, errores de dominio; sin esquema → «Revisar: sin esquema» sin borrar
- [ ] T007 Ciclo de periodos en `apps/core/services/period_lifecycle.py`: `close_and_open_next` clona el esquema al siguiente, recalcula una vez y congela el cerrado, todo en el mismo `atomic`; `pending_activity_counts` cuenta resultados sin publicar o en «Revisar»
- [ ] T008 [P] Prueba de contrato `apps/arena_impact/tests/test_scheme.py` (esqueleto con fixtures: periodo, reuniones, personas por área) y `test_access_coverage` en verde

**Checkpoint**: modelos migrados en BD de pruebas, permisos registrados, motor ramificado por tipo.

## Phase 3: US1 — Catálogo de reuniones y eventos (P1)

**Prueba independiente**: crear un evento, editar su permanencia, desactivarlo; con historial no se puede quitar.

- [ ] T009 [US1] `apps/core/services/arena_impact_meetings.py`: alta/edición/validación por tipo, `toggle` (bloquea con ponderación > 0 en esquema vigente, FR-035), reclasificación de sesiones con conteos (FR-036)
- [ ] T010 [P] [US1] `apps/arena_impact/forms.py`: `MeetingForm` (recurrente/evento, `rules` con campos explícitos y bandas) y paso de confirmación
- [ ] T011 [US1] Vistas y rutas `meetings`, `meeting_new`, `meeting_edit`, `meeting_toggle` en `apps/arena_impact/views.py` y `urls.py` (`@login_required` + `@requires`)
- [ ] T012 [P] [US1] Plantillas `templates/arena_impact/meetings.html`, `_meeting_row.html`, `_meeting_drawer_form.html`: drawer `w-3/4`, Ver/Editar + `_confirm` (`power`/`power-off`), «+ Nueva reunión», búsqueda htmx, vacío/carga/error; alternancia recurrente/evento con Alpine local
- [ ] T013 [US1] Pruebas en `test_scheme.py`: alta evento/serie, validación por tipo, toggle bloqueado, reclasificación con conteo, 403 sin permiso

## Phase 4: US2 — Cargar asistencia y justificaciones por reunión (P1)

**Prueba independiente**: archivo con clave `junta-cd` subido eligiendo Junta Semanal se rechaza; eligiendo CD se procesa y no se duplica.

- [ ] T014 [US2] `apps/core/services/arena_attendance_parsers.py`: leer `Reunión` y `Clave` del encabezado; `arena_attendance_import.py`: ligar lote/sesiones a la reunión elegida, error duro por clave distinta, aviso sin clave, idempotencia por (reunión, tipo, sha256); `Justification.row_hash` incluye el slug (lotes nuevos)
- [ ] T015 [P] [US2] Plantillas de prompts `apps/arena_impact/prompts/attendance_v2.md` y `justifications_v2.md` con `{{reunion}}`, `{{clave}}`, `{{chat}}` y la indicación del chat; `prompt_texts.py` genera por reunión; actualizar `test_prompt_constants_match_files`
- [ ] T016 [US2] Time Off transversal en `apps/core/services/arena_attendance_timeoff.py` y `arena_attendance_import.py`: índice por `session.id`, iterar todas las reuniones activas, reaplicar todos los lotes tras cualquier carga y llamar `recompute(period)`
- [ ] T017 [US2] Vista `upload`/`validate`/`create_batch` con `?reunion=` obligatorio (rechazo en servidor), vista `meeting_prompts` (parcial por htmx)
- [ ] T018 [P] [US2] Plantillas `upload.html` (selector obligatorio, subida deshabilitada sin reunión, callout «Elige una reunión»), `_prompts_box.html` (nombre y clave visibles, reutiliza `_prompt_box`), `_validation_report.html` (muestra la reunión y ambos nombres en error)
- [ ] T019 [US2] Archivos de ejemplo inventados `specs/013-impacto-arena-esquema-reuniones/fixtures/` (`asistencia_be_arena.md`, `asistencia_cd.md`, `justificaciones_cd.md`) y pruebas: reunión equivocada, sin clave, idempotencia, Be Arena con el mismo formato, avisos idénticos en dos reuniones, Time Off en dos reuniones el mismo día

## Phase 5: US3 — Matriz de ponderación por área y reunión (P1)

**Prueba independiente**: Analítica 50/0/50 y Consultoría 100/0/0 guardan; una fila de 90 % se rechaza (también con payload manipulado).

- [ ] T020 [US3] `arena_impact_scheme.py`: `save_matrix` (100.00 exactos por fila con `select_for_update`, residuo explícito, copiar esquema, filas nuevas en 0 %, sin cambios en periodo cerrado, confirmación con conteo de calificaciones afectadas y recálculo, FR-012/014/015/016/017/040)
- [ ] T021 [P] [US3] `forms.py`: `SchemeForm` (celdas decimales 0–100, dos posiciones) y `scheme_preview`
- [ ] T022 [US3] Vistas/rutas `scheme`, `scheme_save`, `scheme_preview`, `scheme_copy`
- [ ] T023 [P] [US3] `templates/arena_impact/scheme.html`, `_scheme_matrix.html`, `_scheme_preview.html`: matriz con `aria-label` por celda, suma por fila con Alpine local y `aria-live`, errores por fila `role="alert"`, Guardar deshabilitado con filas ≠ 100, columnas/área sticky, `overflow-x-auto`, aviso de cambios sin guardar, solo lectura con callout `lock` en periodo cerrado
- [ ] T024 [US3] Pruebas: suma 100, 33.33×3 rechazada con residuo, área nueva en 0 % bloquea, copiar, periodo cerrado, payload manipulado

## Phase 6: US4 — Calificaciones, ajuste y publicación (P2)

**Prueba independiente**: 3.5 con ajuste −0.5 publica 3.0 con bitácora.

- [ ] T025 [US4] Cálculo en `arena_impact_scheme.py`: faltas Σ(1−crédito), bandas por reunión (evento `[[0,4],[null,1]]`), `NO_DATA` (sin sesiones válidas / todo justificado neutral), ventana `hire_date`/`inactive_since`, `sin_area`, `cambio_de_area`, combinador con renormalización y `ROUND_HALF_UP`, `bulk_*`
- [ ] T026 [US4] Ajuste en `arena_impact_scheme.py`: `DELTA/FIXED`, tope acumulado con `select_for_update`, ajuste inverso con `reverts`, `FIXED` sobre persona sin calculada → «Revisar», `score_reviewed`
- [ ] T027 [US4] Publicación por persona (atómica, reporte de fallas, `[IA-auto]…[/IA-auto]`, `stale`), `final_flow.recompute_final_score`, periodo cerrado con `period.closed.correct` + motivo; retirar `use_suggestion` (redirige) y volver solo lectura la captura manual en `apps/evaluations/views.py` para personas publicadas
- [ ] T028 [P] [US4] `forms.py`: `AdjustForm`, `PublishForm`; vistas/rutas `scores`, `score_detail`, `score_adjust`, `score_reviewed`, `scores_publish`, `scores_export`
- [ ] T029 [P] [US4] `templates/arena_impact/scores.html`, `_scores_table.html`, `_score_drawer.html`, `_adjust_modal.html`, `_publish_modal.html`: columnas y badges según el plan (ícono + texto), filtros htmx con `hx-sync`, `info_tip`, exportar CSV; `evaluations/arena_impact.html` muestra la publicada y enlaza
- [ ] T030 [US4] Pruebas: Analítica (4+3)/2 = 3.5; Consultoría 2 faltas = 2.0 sin CD; reunión sin sesiones se excluye; baja y sin área en «Revisar»; ajuste fuera de tope/rango; publicar dos veces; falla parcial; captura manual solo lectura; `assertNumQueries` constante con ~90 personas; `recompute` < 30 s con 6 reuniones

## Phase 7: US5 — Matriz de asistencia por reunión e ingreso (P2)

- [ ] T031 [US5] `apps/core/services/arena_attendance_matrix.py`: `build(meeting=…)`, «No aplica» para áreas con 0 %, usuarios con `hire_date ≤ period.end_date` y ventana propia; `matrix.html`/`_matrix_table.html` con selector de reunión que conserva `?periodo=` y filtros
- [ ] T032 [US5] Pruebas: cambio de reunión, «No aplica», sin faltas antes del ingreso ni después de la baja, sin fecha de ingreso se espera siempre; escritura bloqueada en periodo `FROZEN` (`set_override`, carga tardía)

## Phase 8: US6 — Migración y comando de datos (P1)

- [ ] T033 [US6] `apps/arena_impact/migrations/0006_scheme_data.py` (solo siembra/copia, idempotente, `reverse_code`): serie actual → «Junta Semanal» (`junta-semanal`), reuniones `be-arena-online` y `junta-cd` (inactiva), un esquema por periodo con 100 % Junta Semanal, `LEGACY` desde lo publicado en `ArenaImpactScore`
- [ ] T034 [US6] `apps/arena_impact/management/commands/impact_scheme_backfill.py` (`--dry-run`/`--apply`): calcula el periodo abierto con el método nuevo, no publica; conteos antes/después
- [ ] T035 [US6] Simulación contra Neon: conteos de periodos, sesiones, outcomes, `ArenaImpactScore` y `FinalScore` antes/después; registrar en `docs/CONTEXTO_Sistema.md`; migrar con la URL unpooled **antes** del push

## Phase 9: Pulido y controles de entrega

- [ ] T036 Ayuda `templates/help/_tab_impacto_arena.html` + `apps/core/services/help_center.py`: flujo por reunión, esquema 100 %, ajuste con motivo, publicar, calculada/ajuste/publicada; `info_tip`
- [ ] T037 [P] Pruebas de interfaz (quickstart Q8): `aria-label` y sticky en la matriz, `disabled` en cerrado, botones de fila sin texto, sin `fetch(`/`style=` en `templates/arena_impact/`, menú `also_active`/breadcrumb, 403 sin permiso
- [ ] T038 [P] Recompilar CSS (`./tailwindcss.exe -i static/src/input.css -o static/css/app.css --minify`), revisar `{% static_v %}`
- [ ] T039 Auditorías antes del commit: `frontend-auditor` → CUMPLE, revisión de backend contra el checklist de la auditoría, `stop_checks.py` (sin `models.py` sin migración), `test_access_coverage` + `test_shared_components` en verde
- [ ] T040 Revisión manual en Chrome a 1440 px y 390 px (temas `arena` y `business`) con el quickstart Q1–Q8
- [ ] T041 Actualizar `CLAUDE.md` (sección Impacto Arena: reuniones, esquema, listado, comando de backfill) y `docs/CONTEXTO_Sistema.md`; commit, push y verificación del despliegue/CI

## Dependencias y orden

- Fase 1 → Fase 2 (bloquea todo) → US1, US2, US3 (paralelas entre sí tras Fase 2; US2 requiere US1 para elegir reunión) → US4 (requiere US2 y US3) → US5 (requiere US1 y US3) → US6 puede prepararse en paralelo pero se ejecuta **después** de migrar Neon y desplegar → Fase 9.
- Dentro de cada historia: servicio → forms → vistas → plantillas → pruebas.

## Estrategia

- **MVP**: Fases 1–2 + US1 + US2 + US3 + US6 (catálogo, carga por reunión, matriz de ponderación y migración sin pérdida); US4 y US5 se entregan en un segundo incremento.
- Entrega por pasos con commit por historia; ningún push sin migrar Neon antes.

## Parámetros de control por fase (resumen)

- **Backend**: servicios con `transaction.atomic`; forms en todo POST; sin N+1 (`assertNumQueries`); `FROZEN/LEGACY` inmutables; ponderaciones solo en el combinador; unicidades de idempotencia; ajustes append-only; bitácora; permisos fail-closed.
- **Frontend**: lista «Todas las pantallas» y por pantalla del plan (componentes reales, patrón drawer/modal/pantalla completa, htmx con `hx-indicator` + toast, ARIA y contraste AA, periodo cerrado en solo lectura).
- **Datos**: migrar → desplegar → backfill con `--dry-run`; conteos antes/después registrados.
