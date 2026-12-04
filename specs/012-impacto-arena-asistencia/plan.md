# Implementation Plan: Impacto Arena — matriz de asistencia a la Junta Semanal y justificaciones

**Branch**: `012-impacto-arena-asistencia` (el repo trabaja en `main`; la rama es solo etiqueta de Spec Kit) | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

**Input**: `specs/012-impacto-arena-asistencia/spec.md` (v2, con archivos de ejemplo y decisiones D1–D9).

## Summary

Talento sube dos `.md` (asistencia y justificaciones, generados con prompts de Claude sobre Teams). La plataforma:
1. **Valida y analiza** los archivos de forma determinista (`apps/core/services/arena_attendance_*.py`).
2. **Asigna nombres** a colaboradores (reglas + alias confirmados) y **reconoce las sesiones** de la serie «Junta Semanal».
3. **Interpreta las justificaciones con Haiku 5.5** enviándole el archivo + catálogo de personas y proyectos con miembros; valida lo devuelto y **expande proyectos a miembros vigentes** en código.
4. **Calcula** estados por persona y sesión, tasa y score 1–4 sugerido, con **parámetros versionados**.
5. Muestra una **matriz filtrable** (periodo · área · equipo · persona), cola de revisión, parámetros y la **sugerencia** dentro de la pantalla de Impacto Arena; guía en el **Centro de ayuda**.

Enfoque técnico: app Django nueva `apps/arena_impact` (modelos, vistas delgadas, plantillas) con la lógica en `apps/core/services/` (Constitución II); IA detrás de una interfaz inyectable para pruebas sin red; todo idempotente, por lotes y reanudable por la limitación serverless de Vercel.

## Technical Context

**Language/Version**: Python (el de la `.venv` del proyecto, ≥ 3.10) · Django 6.0.x

**Primary Dependencies**: existentes (Django, django-simple-history, psycopg, PyYAML, whitenoise) + **`anthropic` 1.x** (nueva; usa `httpx2`). Sin librerías de coincidencia aproximada (se usa `unicodedata` + conjuntos de palabras). Frontend: daisyUI 5 + htmx + Alpine local, Lucide.

**Storage**: Neon Postgres, esquema `"talento-app"`. Tablas nuevas aditivas (§ data-model). Los `.md` cargados se guardan como texto en la BD (Vercel no escribe en disco).

**Testing**: pytest + pytest-django contra Neon (`--reuse-db`, sin paralelo); `scripts/pytest_changed.py`; IA simulada; sin red en pruebas.

**Target Platform**: Vercel (WSGI, función con límite de 4.5 MB por petición) + Neon; navegador de escritorio de Talento.

**Project Type**: aplicación web Django (monolito por apps).

**Performance Goals**: carga de un semestre (≈ 26 sesiones × ~80 filas y decenas de avisos) procesada en **lotes de < 60 s** por petición; matriz (≈ 80 personas × 26 sesiones ≈ 2 000 celdas) renderizada en < 2 s con consultas agrupadas.

**Constraints**: Vercel no corre migraciones (aplicar a Neon antes del push); sin `fetch` en Alpine; sin estado fuera de la BD; la IA no puede bloquear el flujo (E24); Haiku 5.5 **rechaza `temperature`/`top_p`/`top_k` no predeterminados** (400) → no se usan; esfuerzo por defecto `medium`, se fija explícitamente.

**Scale/Scope**: ~80 usuarios activos, una serie de juntas, un semestre ≈ 26 sesiones; cargas «un par de veces por semestre»; 1 llamada a la IA por ~25 avisos.

## Constitution Check

*GATE: pasa antes de Phase 0 y se re-evalúa tras Phase 1.*

| Principio | Cumplimiento en este plan | Resultado |
|---|---|---|
| **I. Permisos = matriz de perfiles** | Claves nuevas `arena_attendance.manage` / `arena_attendance.view` en `registry.py` con rutas listadas; fila en `seed.py` y `legacy.py`; **migración de datos `0007_arena_attendance_grants`** (patrón de `0006`); toda vista con `@login_required` + `@requires`; nunca por rol; `test_access_coverage` en verde; solo Talento (T) concede. | PASA |
| **II. Lógica en servicios** | Reglas en `apps/core/services/arena_attendance_*.py` (parsers, matching, interpretación IA, motor, matriz, parámetros); vistas validan con Django Forms y llaman servicios; `transaction.atomic` en escrituras multi-modelo; `select_related/prefetch_related` en la matriz. | PASA |
| **III. Integridad de evaluaciones** | No toca cuestionarios ni respuestas. «Usar» escribe `ArenaImpactScore` solo con acción explícita, respeta **periodos CERRADOS** (solo con `period.closed.correct` + motivo) y recalcula `FinalScore` por `final_flow`. Resultados congelados con su versión de parámetros. | PASA |
| **IV. Diseño único con arena-crm** | Plantillas con daisyUI/tokens, Lucide, htmx, modal `_modal`, sin `style=`/emojis/`fetch`; menú como datos en `navigation.py`; botones de CRUD con `_row_action`/`_create_button`; revisión por `frontend-auditor` antes del commit. | PASA |
| **V. Pruebas con cada cambio** | Pruebas compactas por escenario sobre los archivos de `fixtures/`; IA inyectada; `test_access_coverage`; ≤ 3 min locales. | PASA |
| **VI. Datos de producción** | Migraciones **solo aditivas**; se aplican a Neon (URL directa) **antes** del push; esquema `"talento-app"`; **la clave de Anthropic no entra al repo** (variable de entorno); datos de prueba con personas reales **no** se usan en pruebas automáticas (usuarios de fábrica). | PASA |
| **VII. Español de México, código en inglés** | UI en español con acentos y «ponderación»; identificadores en inglés. | PASA |

**Re-evaluación tras Phase 1**: sin cambios; ninguna violación que justificar.

## Project Structure

### Documentation (this feature)

```text
specs/012-impacto-arena-asistencia/
├── spec.md              # especificación v2
├── plan.md              # este archivo
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   ├── routes.md           # URL, permiso, método, parcial htmx
│   ├── file-formats.md     # gramática de los dos .md
│   └── ai-interpretation.md# solicitud/respuesta de Haiku + validación
├── prompts/             # Prompt_Justificaciones.v2.md, Prompt_Asistencia.v1.md (ya creados)
├── fixtures/            # archivos de prueba + README con resultados esperados (ya creados)
└── tasks.md             # lo genera /speckit-tasks (no este comando)
```

### Source Code (repository root)

```text
apps/arena_impact/                       # app nueva (modelos, formularios, vistas delgadas)
├── __init__.py  apps.py  admin.py
├── models.py                            # MeetingSeries, ImportBatch, MeetingSession, AttendanceRecord, PersonAlias,
│                                        # TeamAlias, Justification, JustificationItem, SessionOutcome,
│                                        # ImpactParameterSet, AttendanceScore
├── forms.py                             # UploadForm, ParametersForm, ReviewDecisionForm, OverrideForm
├── views.py  urls.py                    # upload, validate, process, review, matrix, cell, export, parameters, use
├── migrations/0001_initial.py  0002_seed_series_and_parameters.py
├── prompts/interpret_justifications_v1.md
├── prompts/teams/Prompt_Justificaciones.v2.md  Prompt_Asistencia.v1.md   # copias que sirve la ayuda
└── tests/                               # test_parsers.py, test_matching.py, test_engine.py, test_interpretation.py,
                                         # test_flow.py, test_views_permissions.py, test_help_center_tab.py
apps/core/services/
├── arena_attendance_parsers.py          # analizadores estrictos de los dos .md (+ reporte de errores por línea)
├── arena_attendance_matching.py         # normalización y coincidencia de nombres, alias
├── arena_attendance_ai.py               # cliente Anthropic, catálogo, esquema, validación, caché, reintentos
├── arena_attendance_engine.py           # sesiones de la serie, permanencia, estados, tasa, score (funciones puras)
├── arena_attendance_import.py           # orquestación por lotes: validar → procesar → revisión → recalcular
├── arena_attendance_matrix.py           # consulta/filtros/agregados y exportación CSV
└── arena_attendance_params.py           # versiones, vista previa de impacto, periodos cerrados
apps/access/                             # registry.py (+rutas), seed.py, legacy.py, migrations/0007_arena_attendance_grants.py
apps/core/navigation.py                  # carpeta «Impacto Arena» (Calificación · Asistencia · Matriz · Parámetros)
apps/core/services/help_center.py        # pestaña «impacto_arena» (visible con arena_attendance.manage)
apps/evaluations/views.py  + templates/evaluations/arena_impact.html   # columna «Asistencia sugerida» + «Usar»
templates/arena_impact/                  # upload.html, _validation_report.html, _progress.html, review.html, matrix.html,
                                         # _matrix_table.html, _cell_modal.html, parameters.html
templates/help/_tab_impacto_arena.html   # guía paso a paso + prompts con botón Copiar
config/settings.py  config/urls.py  requirements.txt   # INSTALLED_APPS, ruta, ANTHROPIC_*; dependencia anthropic
```

**Structure Decision**: app propia `apps/arena_impact` (modelos y vistas) separada de `evaluations` para no mezclar el motor de asistencia con los tres pilares; la lógica vive en `apps/core/services/` por la Constitución II (como `learning_flow`, `three_sixty`).

## Complexity Tracking

| Desviación | Por qué hace falta | Alternativa más simple descartada |
|---|---|---|
| Dependencia externa nueva (API de Anthropic) | Los avisos traen apodos y typos («MGR», «Alex Ruiz») que ninguna regla fija cubre (D1) | Solo reglas + confirmación manual: se rechazó por costo de revisión y fragilidad |
| App nueva con 11 modelos | Motor de asistencia versionado, auditable y recalculable | Guardar JSON en `evaluations`: imposible filtrar por área/equipo/persona ni auditar |
| Procesamiento por lotes con cursor | Vercel serverless sin worker; 4.5 MB por petición | Una sola petición larga: expone a tiempos de espera |
