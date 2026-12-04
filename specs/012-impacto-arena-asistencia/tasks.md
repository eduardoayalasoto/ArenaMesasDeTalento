---

description: "Tareas — Spec 012: Impacto Arena, matriz de asistencia y justificaciones"
---

# Tasks: Impacto Arena — matriz de asistencia a la Junta Semanal y justificaciones

**Input**: `specs/012-impacto-arena-asistencia/` (spec.md, plan.md, research.md, data-model.md, contracts/, quickstart.md, fixtures/)
**Prerequisites**: plan.md, spec.md · **Tests**: incluidos (Constitución V; spec §14) · **Despliegue**: solo al final y con visto bueno del usuario.

## Formato: `[ID] [P?] [Story] Descripción con ruta`
- **[P]** = paralelizable (archivos distintos, sin dependencias pendientes). **[US#]** = historia de usuario.

## Historias de usuario (derivadas del spec)
| Id | Historia | Prioridad |
|---|---|---|
| US1 | Talento sube el reporte de asistencia y ve la **matriz** (por periodo, área, equipo, persona) con estados calculados | P1 (MVP) |
| US2 | Talento sube las **justificaciones**; Haiku las interpreta con el catálogo; revisa lo dudoso y se aplican a la matriz | P1 |
| US3 | Talento **configura parámetros** versionados (con vista previa) y se recalcula | P2 |
| US4 | **Score sugerido** (1–4) dentro de Impacto Arena con botón «Usar» | P2 |
| US5 | **Ayuda**: pestaña «Impacto Arena» con pasos y prompts copiables | P3 |

---

## Phase 1: Setup

- [ ] T001 Agregar `anthropic>=1,<2` a `requirements.txt` e instalarla en la `.venv`; añadir `ANTHROPIC_API_KEY`/`ANTHROPIC_MODEL` (default `claude-haiku-5-5`) en `config/settings.py` leyendo del entorno (sin valor por defecto de clave).
- [ ] T002 Crear la app `apps/arena_impact/` (`__init__.py`, `apps.py`, `admin.py`, `views.py`, `urls.py`, `forms.py`, `tests/__init__.py`, carpeta `migrations/`) y registrarla en `INSTALLED_APPS` y en `config/urls.py` (`path("impacto-arena/", include("apps.arena_impact.urls"))`).
- [ ] T003 [P] Copiar los prompts a `apps/arena_impact/prompts/teams/` (`Prompt_Justificaciones.v2.md`, `Prompt_Asistencia.v1.md`) y crear `apps/arena_impact/prompts/interpret_justifications_v1.md` (instrucciones fijas de la IA según `contracts/ai-interpretation.md`).
- [ ] T004 [P] Crear `apps/arena_impact/tests/conftest.py` con fábricas mínimas (usuarios anonimizados, Departamento/Posición, Proyecto + `ProjectMembership`, periodo, serie) y un `FakeInterpreter` inyectable.

## Phase 2: Foundational (bloquea todas las historias)

- [ ] T005 Definir en `apps/arena_impact/models.py` los 11 modelos de `data-model.md` (`MeetingSeries`, `ImportBatch`, `MeetingSession`, `AttendanceRecord`, `PersonAlias`, `TeamAlias`, `Justification`, `JustificationItem`, `SessionOutcome`, `ImpactParameterSet`, `AttendanceScore`) con `HistoricalRecords` donde se indica, únicos e índices.
- [ ] T006 Generar `apps/arena_impact/migrations/0001_initial.py` (`makemigrations`) y revisar que sea solo aditiva.
- [ ] T007 Crear `apps/arena_impact/migrations/0002_seed_series_and_parameters.py`: serie «Junta Semanal Arena Analytics» (chats «Junta Semanal Arena Analytics» y «Justificaciones», viernes 10:00–11:00) y `ImpactParameterSet` v1 con los valores iniciales; precarga `excluded_user_ids` buscando por nombre las 3 cuentas técnicas (omite las que no existan).
- [ ] T008 Registrar permisos en `apps/access/registry.py`: módulo «Impacto Arena» en `MODULES`, `PermissionDef` `arena_attendance.manage` y `arena_attendance.view` con las rutas de `contracts/routes.md`.
- [ ] T009 [P] Agregar las dos claves a `apps/access/seed.py` y `apps/access/legacy.py` con `(N, N, N, T)`.
- [ ] T010 Crear `apps/access/migrations/0007_arena_attendance_grants.py` (calco de `0006_three_sixty_grants`) que concede las claves nuevas solo a los perfiles según `SEED_MATRIX`.
- [ ] T011 [P] Esqueleto de servicios en `apps/core/services/`: `arena_attendance_params.py` (dataclass `Params` + `defaults()`, `current()`, validación de límites), `arena_attendance_parsers.py` y `arena_attendance_matching.py` (firmas vacías con docstrings).
- [ ] T012 Ejecutar `makemigrations --check`, `manage.py check` y `apps/core/tests/test_access_coverage.py` (debe fallar solo por rutas aún sin vista, o pasar si se registran después); anotar el estado.

**Checkpoint**: base de datos y permisos listos; las historias pueden empezar.

---

## Phase 3: US1 — Asistencia → matriz (P1, MVP)

**Meta**: cargar el `.md` de asistencia, reconocer sesiones de la serie, asignar nombres y ver la matriz con estados (sin justificaciones).
**Prueba independiente**: con `fixtures/Asistencia_…md` y usuarios de fábrica, la matriz de noviembre da PRESENTE/PARCIAL/FALTA esperados, las 3 sesiones fuera de horario/segunda sesión no cuentan y un viernes sin bloque es hueco.

### Tests (primero, deben fallar)
- [ ] T013 [P] [US1] `apps/arena_impact/tests/test_parsers.py`: analizador de asistencia (formato válido, columnas opcionales, errores por línea, `Sesiones: N` ≠ filas, `(externo)`, archivo «Sin sesiones…»).
- [ ] T014 [P] [US1] `apps/arena_impact/tests/test_matching.py`: normalización (acentos, orden «Apellido, Nombre»), subconjunto de palabras con candidato único, ambiguos, alias confirmado, externo.
- [ ] T015 [P] [US1] `apps/arena_impact/tests/test_engine.py`: reconocer sesión de la serie (`series_window_min`, dos sesiones mismo día, `PENDING_REVIEW` por duración/asistentes, `NO_DATA`), referencia `max_presence`, tabla §7.3 sin avisos, bordes 74.9/75 y 24.9/25, esperados = todos los activos menos excluidos.
- [ ] T016 [P] [US1] `apps/arena_impact/tests/test_views_permissions.py`: 403 a Colaborador/Lead/Director en upload/validate/process/matrix/cell/export; Talento 200.

### Implementación
- [ ] T017 [US1] Implementar `parse_attendance(text)` en `apps/core/services/arena_attendance_parsers.py` (encabezado, metadatos, tabla por nombre de columna, validaciones y advertencias de `contracts/file-formats.md`) devolviendo `ParseResult` con filas, metadatos, errores (línea, causa) y advertencias.
- [ ] T018 [P] [US1] Implementar normalización y `match_person(raw_name, users, aliases)` en `apps/core/services/arena_attendance_matching.py` (CONFIRMED/SUGGESTED/AMBIGUOUS/UNASSIGNED/EXTERNAL con candidatos).
- [ ] T019 [US1] Implementar el motor en `apps/core/services/arena_attendance_engine.py`: reconocer sesiones, `reference_min`, `presence_pct`, `compute_outcome(...)` (estados sin avisos), `recompute_session(session)` idempotente que escribe `SessionOutcome` respetando `override_*` y `counts`; `expected_users()` (activos menos `excluded_user_ids`).
- [ ] T020 [US1] Implementar la orquestación en `apps/core/services/arena_attendance_import.py`: `validate_files`, `create_batch` (huella `sha256`, idempotencia), `process_attendance_chunk(batch)` (crea sesiones/registros por lotes, asigna nombres, marca sesiones `OUT_OF_SERIES`/`PENDING_REVIEW`/`NO_DATA`, recalcula) dentro de `transaction.atomic`.
- [ ] T021 [P] [US1] Formularios en `apps/arena_impact/forms.py`: `UploadForm` (1–2 archivos `.md`, tope 1 MB, extensión), `MatrixFilterForm`.
- [ ] T022 [US1] Vistas de carga en `apps/arena_impact/views.py` + `urls.py` (`upload`, `validate`, `create_batch`, `process`) con `@login_required` + `@requires("arena_attendance.manage")` y parciales htmx.
- [ ] T023 [P] [US1] Plantillas `templates/arena_impact/upload.html`, `_validation_report.html`, `_progress.html` (daisyUI, htmx, Lucide, sin `style=`; zona de arrastre con Alpine solo local).
- [ ] T024 [US1] Servicio de matriz en `apps/core/services/arena_attendance_matrix.py`: filtros `period`, `department`, `project` (membresía vigente por fecha), `q`, `state`, `reason`; agregados por persona y por sesión; consultas con `select_related`/`prefetch_related`.
- [ ] T025 [US1] Vistas `matrix` y `cell` (modal de detalle) + `urls.py` con `@requires("arena_attendance.view")`; plantillas `matrix.html`, `_matrix_table.html`, `_cell_modal.html` (ícono de estado con tooltip, huecos visibles, banner de pendientes).
- [ ] T026 [US1] Vista y servicio de **ajuste manual** (`override`, motivo obligatorio, `OverrideForm`) que sobrevive a recálculos; `_cell_modal.html` con el formulario.
- [ ] T027 [US1] Vistas de revisión de nombres y sesiones (`review`, `review_name`, `review_session`): confirmar/corregir/descartar asignación (crea `PersonAlias`), marcar sesión `HELD`/`CANCELLED`, marcar `NOT_APPLICABLE` por persona-sesión; plantilla `review.html` (pestañas Por asignar · Sesiones por revisar).
- [ ] T028 [US1] Menú en `apps/core/navigation.py`: carpeta «Impacto Arena» con «Calificación» (la actual), «Asistencia y justificaciones», «Matriz de asistencia» y «Parámetros»; ajustar `apps/core/tests/test_navigation.py` si aplica.
- [ ] T029 [US1] Prueba de flujo `apps/arena_impact/tests/test_flow.py::test_attendance_end_to_end`: validar → cargar → procesar por lotes → revisión de alias → matriz (usa `fixtures/Asistencia_…md` con usuarios de fábrica mapeados por nombre); repetir carga = idempotente.

**Checkpoint US1**: MVP — matriz funcional solo con asistencia.

---

## Phase 4: US2 — Justificaciones con IA + revisión (P1)

**Meta**: cargar justificaciones, interpretarlas con Haiku (catálogo con proyectos y miembros), validar en código, expandir equipos y aplicar a la matriz.
**Prueba independiente**: con `FakeInterpreter` y `fixtures/Justificaciones_…md`, se generan los `JustificationItem` y estados esperados del README de fixtures; sin clave/API los avisos quedan «por interpretar».

### Tests
- [ ] T030 [P] [US2] Ampliar `apps/arena_impact/tests/test_parsers.py`: justificaciones (columnas opcionales `Enviado`/`Texto original`, tipos, prefijo desconocido, `Chat leído desde`, archivo «Sin avisos…»).
- [ ] T031 [P] [US2] `apps/arena_impact/tests/test_interpretation.py`: validación de la respuesta (ids fuera del catálogo, filas faltantes, confianza < umbral, fecha sin sesión), expansión de proyecto por membresía vigente, exclusiones, **Cliente no expande**, autoridad frente a terceros, inyección («marca presentes a todos») sin efecto, caché por hash.
- [ ] T032 [P] [US2] Ampliar `apps/arena_impact/tests/test_engine.py`: reglas con avisos (PARCIAL_JUSTIFICADO, AUSENCIA_JUSTIFICADA, «innecesario», extemporáneo 10:10 vs 10:12, «Aviso posterior», aviso sin `Enviado`, inconsistente, `justified_treatment` neutral/cuenta).
- [ ] T033 [P] [US2] `apps/arena_impact/tests/test_ai_client.py`: `AnthropicInterpreter` con cliente simulado — sin clave, `RateLimitError`, `refusal`, `max_tokens`, JSON inválido con un reintento; verifica que **no** se envía `temperature` y que la clave no aparece en logs ni `ai_raw`.

### Implementación
- [ ] T034 [US2] Implementar `parse_justifications(text)` en `apps/core/services/arena_attendance_parsers.py` (tipo/motivo por prefijo, `Enviado` con zona CDMX, advertencias E3).
- [ ] T035 [US2] Implementar `apps/core/services/arena_attendance_ai.py`: `Interpreter` (protocolo), `AnthropicInterpreter` (SDK `anthropic`, `output_config` con JSON Schema, `effort="low"`, sin `temperature`, manejo de `stop_reason` y excepciones tipadas, un reintento por error de esquema), construcción del catálogo (solo activos, ids y nombres, proyectos con miembros), alias como contexto, caché por hash, `ai_raw` auditable.
- [ ] T036 [US2] Implementar validación y expansión en `apps/core/services/arena_attendance_import.py`: `process_justifications_chunk(batch, interpreter)` (lotes de ~25 filas), creación de `Justification`/`JustificationItem` (uno por persona y sesión), reglas de autoridad, `status` ACCEPTED/TO_CONFIRM/LATE_NOTICE, estados `ai_status` (DONE/PENDING/FAILED/MANUAL).
- [ ] T037 [US2] Integrar avisos en `arena_attendance_engine.py` (`compute_outcome` con `JustificationItem` aceptados, margen `notice_margin_min`, tratamiento de justificadas, flags) y recalcular las sesiones afectadas.
- [ ] T038 [US2] Vistas `review_notice` y captura manual de un aviso (formulario `ManualNoticeForm`: persona(s), sesión, tipo, motivo) en `views.py`/`urls.py`/`forms.py`; guardar `TeamAlias` al resolver un equipo; pestaña «Por confirmar» en `review.html` con la cita original.
- [ ] T039 [US2] Reintento de lotes «por interpretar» en `process` (botón «Reintentar») y aviso en la pantalla de carga cuando falta `ANTHROPIC_API_KEY`; mensaje de privacidad (qué viaja a Anthropic).
- [ ] T040 [US2] Prueba de flujo `test_flow.py::test_justifications_end_to_end` con `FakeInterpreter` y `fixtures/Justificaciones_…md`: resultados del README (13/11 equipo «MGR-ops» → miembros vigentes AUSENCIA_JUSTIFICADA, 27/11 Luis Adrián FALTA por 10:12, Erick con inyección solo él, fecha 18/11 → por confirmar).

**Checkpoint US2**: matriz completa con justificaciones; funciona degradado sin IA.

---

## Phase 5: US3 — Parámetros configurables y versionados (P2)

**Meta**: pantalla de parámetros con vista previa de impacto y recálculo; periodos cerrados protegidos.
**Prueba independiente**: cambiar `reference` a `session` genera versión 2, vista previa cuenta celdas afectadas del 27/11 y recalcula solo periodos no cerrados.

- [ ] T041 [P] [US3] `apps/arena_impact/tests/test_params.py`: validación de límites, nueva versión, vigente por fecha, vista previa sin escribir, periodo CERRADO intacto, `params_version` por celda.
- [ ] T042 [US3] Completar `apps/core/services/arena_attendance_params.py`: `ParametersForm` ↔ `Params`, `create_version()`, `preview_impact(new_params)` (conteo de celdas/personas que cambian), `recompute_open_periods()` respetando `EvaluationPeriod.Status.CERRADO`.
- [ ] T043 [US3] Vistas `parameters` y `parameters_preview` + `ParametersForm` por secciones en `forms.py`; plantilla `templates/arena_impact/parameters.html` (valor inicial, versión actual, vista previa htmx, bitácora de versiones).
- [ ] T044 [US3] Selector de **usuarios excluidos** y tabla de **bandas** (cuando `score_method="bands"`) en la pantalla de parámetros; prueba en `test_params.py`.

---

## Phase 6: US4 — Score sugerido en Impacto Arena (P2)

**Meta**: calcular `AttendanceScore` y mostrarlo junto a la captura manual, con «Usar».
**Prueba independiente**: con celdas conocidas, la tasa y el score lineal coinciden; «Usar» escribe `ArenaImpactScore` con nota y recalcula `FinalScore`; periodo cerrado bloquea.

- [ ] T045 [P] [US4] `apps/arena_impact/tests/test_score.py`: tasa (denominador sin neutrales, «sin datos» ≠ 4), lineal y bandas, `min_sessions`, muestra pequeña, «Usar» (nota, `FinalScore`, 409 en periodo cerrado sin `period.closed.correct`).
- [ ] T046 [US4] Implementar `compute_attendance_score(user, period)` y `recompute_scores(period)` en `arena_attendance_engine.py`; escribir `AttendanceScore` tras cada recálculo.
- [ ] T047 [US4] Servicio `apply_suggestion(user, period, actor)` en `arena_attendance_matrix.py` (o `arena_attendance_import.py`): `transaction.atomic`, `ArenaImpactScore.update_or_create` + línea en `notes`, `final_flow.recompute_final_score`; vista `use_suggestion` (409 si CERRADO sin permiso).
- [ ] T048 [US4] Mostrar la columna «Asistencia sugerida» y el botón «Usar» (htmx) en `apps/evaluations/views.py` y `templates/evaluations/arena_impact.html`; ajustar `apps/core/tests/test_arena_impact_autosave.py` si cambia el contexto.

---

## Phase 7: US5 — Ayuda en el Centro de ayuda (P3)

**Meta**: pestaña «Impacto Arena» con pasos, formato esperado y prompts con botón Copiar, solo para quien tiene `arena_attendance.manage`.
**Prueba independiente**: Talento ve la pestaña; Colaborador/Lead/Director no.

- [ ] T049 [P] [US5] Ampliar `apps/core/tests/test_help_center.py` (o `apps/arena_impact/tests/test_help_center_tab.py`): la pestaña aparece solo con el permiso; los prompts renderizan sin editar.
- [ ] T050 [US5] Agregar la pestaña `impacto_arena` en `apps/core/services/help_center.py::build` (clave, etiqueta, ícono) y cargar los textos de los prompts desde `apps/arena_impact/prompts/teams/`.
- [ ] T051 [US5] Crear `templates/help/_tab_impacto_arena.html` con pasos numerados (`help_step`): abrir Teams en Edge/Chrome → abrir el chat → extensión de Claude → pegar Prompt A/B (B solo organizador/coorganizador) → descargar → subir; botón *Copiar* (Alpine local), ejemplo del formato y errores comunes; sin emojis ni `style=`.

---

## Phase 8: Polish y transversales

- [ ] T052 [P] Exportación CSV (`export`) con los mismos filtros de la matriz en `views.py` y `arena_attendance_matrix.py`; prueba en `test_views_permissions.py`/`test_flow.py`.
- [ ] T053 [P] Retención: `purge_batch_contents(period)` (parámetro `purge_files_on_close`) y comando `manage.py arena_attendance_recompute` (recalcular periodo/serie) en `apps/arena_impact/management/commands/`.
- [ ] T054 Correr `apps/core/tests/test_access_coverage.py`, `makemigrations --check`, `manage.py check` y las pruebas del cambio con `scripts/pytest_changed.py` (≤ 3 min); corregir lo que falle.
- [ ] T055 Compilar CSS si hay clases nuevas (`.\build_css.ps1`) y verificar `test_shared_components.py`.
- [ ] T056 Revisión de UI con el agente `frontend-auditor` (CUMPLE/NO CUMPLE); corregir hallazgos.
- [ ] T057 Documentar en `docs/CONTEXTO_Sistema.md` (nueva app, rutas, claves, clave de Anthropic compartida con arena-crm, límites de Vercel) y en `CLAUDE.md` una línea de «Impacto Arena: asistencia (spec 012)».
- [ ] T058 Barrido de seguridad: `git diff` sin secretos, sin clave en logs/`ai_raw`, textos de avisos fuera de logs; confirmar que ningún archivo con personas reales entró a pruebas automáticas.
- [ ] T059 Ejecutar la guía `quickstart.md` en local (escenarios 1–6, 8–11; el 7 solo si hay `ANTHROPIC_API_KEY` configurada) y registrar resultados en `specs/012-impacto-arena-asistencia/checklists/validacion.md`.
- [ ] T060 **Despliegue (solo con visto bueno del usuario):** aplicar migraciones a Neon `"talento-app"` por la URL directa, configurar `ANTHROPIC_API_KEY` en Vercel, commit → push → verificar Vercel y CI (`gh run list`).

---

## Dependencias y orden
- Setup (T001–T004) → Foundational (T005–T012) → historias.
- **US1** no depende de otras. **US2** depende de US1 (sesiones, matriz y motor). **US3** y **US4** dependen de US1 (US4 también de US2 para scores con avisos). **US5** es independiente tras Foundational (solo necesita el permiso y los prompts).
- Dentro de cada historia: tests → servicios → vistas/plantillas → flujo.
- Orden sugerido de entrega: US1 → US2 → US3 → US4 → US5 → Polish.

## Paralelismo
- Setup: T003, T004 en paralelo.
- Foundational: T009 y T011 en paralelo (tras T008).
- US1: T013–T016 (tests) en paralelo; T018 y T021 y T023 en paralelo con T017/T019.
- US2: T030–T033 en paralelo.
- US3/US4/US5 pueden avanzar en paralelo una vez cerrada US1 (y US2 para el score con avisos).

## Estrategia
- **MVP = Setup + Foundational + US1**: matriz de asistencia sin IA, ya útil para Talento.
- Entrega incremental: cada historia se prueba y se muestra sola; no se despliega nada hasta T060.
