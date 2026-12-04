# Contexto del Sistema — Mesa de Talento (Arena Analytics)

> Documento de referencia rápida para retomar el proyecto sin leer todo el código.
> Última actualización: 2026-08-10. Ver `docs/historico/contexto-2026-08-10.md` para el detalle de la
> sesión más reciente (folder Catálogos, valor invertido de Escenarios, tablero drag-and-drop
> "Escenario Actual", Retroalimentación en 3 secciones, exporte a Excel).

## 1. Qué es
Webapp interna del **Modelo de Desempeño Analítica 2026**. Cada colaborador se evalúa por **3 pilares** (escala 1–4): **Ownership**, **Entrega de Valor** e **Impacto Arena**. La **calificación final** es el promedio **ponderado por nivel** de los 3 pilares. Reglas de negocio en `docs/KB_Modelo_Desempeno_2026.md` (RN-xx).

## 2. Stack y cómo correr
- **Django 6** + Python (local 3.14 / Vercel 3.12). UI: plantillas Django + **Tailwind v4** (CSS compilado), **Alpine.js**, **htmx**, **Lucide** (iconos). Todo **vendorizado en `static/vendor/`** (sin CDN).
- **BD:** SQLite en local · **Postgres (Neon)** en producción.
- **Correr local:**
  ```powershell
  $env:PYTHONIOENCODING='utf-8'
  .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
  ```
  - Login local: `admin@arena-analytics.com` / `Arena2026!`.
  - **Las plantillas NO se recargan en caliente** en este entorno → reinicia el server tras editar templates.
- **Compilar CSS** (tras editar plantillas/`static/src/input.css`): `.\build_css.ps1` (usa `tailwindcss.exe`; borra `static/css` antes por un bug EEXIST en Windows/OneDrive).
- **Pruebas:** `.\.venv\Scripts\python.exe -m pytest` (40 en verde).

## 3. Estructura (apps)
```
config/            settings, urls, wsgi (DJANGO_SETTINGS_MODULE=config.settings)
api/wsgi.py        entrypoint de Vercel (get_wsgi_application directo)
apps/
  accounts/        User custom (email), perfil, alta/admin de usuarios
  catalog/         Area, SeniorityLevel, PillarWeight, EvaluationPeriod, Project, ProjectMembership + pantallas
  questionnaires/  Template, Section, Question, ScaleOption + editor/versionado
  evaluations/     OwnershipEvaluation, OwnershipAnswer, ValueDeliveryEvaluation, ArenaImpactScore, FinalScore + flujos
  dashboards/      tablero (=resultados), Mi área, Mesa de Talento, avance, exportes, ayuda
  access/          Perfiles y permisos (spec 005): registry.py (catálogo de permisos en código), Profile, ProfileGrant, AccessAuditLog, @requires
  learning/        Arena Learn (spec 004 + 006): CatalogCourse, CourseRequest, ApprovalStep, CourseEvidence, CourseReview, LearningSettings,
                   Tag, TrainingPlan, PlanCourse, PersonalPlan, PersonalPlanItem (data/planes_2026.json = plan 2026 importado)
  core/            services/ (lógica), middleware, context_processors, management/commands (seed*), text, templatetags
templates/         base.html + partials/ + por app
static/            src/input.css, css/app.css (compilado), vendor/ (lucide/alpine/htmx), img/ (logo, favicon)
fixtures/          questionnaires/*.yaml, users.yaml
docs/              KB, plan, progreso, este contexto, Deploy_Vercel, usuarios.csv
```

## 4. Modelo de datos (resumen)
- **User** (`accounts`): `email` (login), `full_name`, `area`→Area, `level`→SeniorityLevel, `role` (COLABORADOR/TALENTO/DIRECTOR), `photo` (obligatoria, se recorta a 400×400), `must_change_password`. Propiedades derivadas: `is_lead` (level.code==LEAD), `is_talento`, `is_director`, `is_admin` (superuser o talento), `leads_projects`.
- **catalog:** `Area` (ID/CD/PM/UXUI), `SeniorityLevel` (JR/MID/SNR/LEAD), `PillarWeight` (pesos por nivel, suman 1.00), `EvaluationPeriod` (PLANEADO/ABIERTO/CERRADO), `Project` (lead, responsable FK, kickoff, target_close, status ON_TRACK/DELAYED, duration_type FINITO/INDEFINIDO), `ProjectMembership`, `ScenarioOption` (catálogo de escenarios de Mesa de Talento; `order` **es el valor de ranking**, mayor = mejor — 5 = Promoción de puesto, 1 = Desempeño no satisfactorio). Editables desde la pantalla de proyecto/escenarios en Talento.
- **questionnaires (spec 008):** `Category` (catálogo común de categorías de pregunta; «General» al 100% en los cuestionarios de Analítica), `TemplateCategory` (peso % de una categoría en un cuestionario, Σ = 100.0), `Question.category` y `Question.weight_pct` (peso dentro de la categoría; nulo = partes iguales; 0 = se califica sin ponderar). `Question.weight` quedó sin uso. El score de Ownership es **ponderado por categorías** (`scoring.ownership_evaluation_score`; desglose en `ownership_category_breakdown`); `manage.py verify_ownership_scores` compara contra el promedio simple y el score guardado.
- **catalog (spec 008):** `Position` (área × nivel → nombre visible: Analítica Junior/Mid/Senior/Lead; CONS Analista/Consultor/Consultor Sr/Gerente; filtros `puesto`/`puesto_de`, servicio `positions`), `Project.suggested_evaluator` (preselección al iniciar Ownership). Pantallas `/catalogo/puestos/` y `/catalogo/categorias/`.
- **questionnaires:** `QuestionnaireTemplate` (kind OWNERSHIP/VALUE_DELIVERY, area, level, version, status BORRADOR/PUBLICADO/ARCHIVADO; solo 1 PUBLICADO por kind/area/level) → `Section` → `Question` (SCALE/TEXT_LONG; desde la spec 007 con campos del checklist: criterio de aceptación, entregable, formato, frecuencia, expectativa por nivel, comentarios y guía — se muestran en "Ver criterio") → `ScaleOption`. **Vigentes: checklists 2027 = Ownership v2** (CD/JR = v3, porque su v2 fue una copia de prueba; 16 publicados desde 2026-10-28; v1 archivada, la conservan las evaluaciones de 2026-S1). Fuente: `docs/Checklists/Versión 2027/*.xlsx` → `scripts/checklists_2027_to_yaml.py` → `fixtures/questionnaires/2027/*.yaml` → `manage.py import_questionnaire_version --dir fixtures/questionnaires/2027 --target-version 2 --publish` (idempotente; rechaza si la versión ya tiene respuestas).
- **evaluations:**
  - `OwnershipEvaluation` (user×project×period, `template`, `status` BORRADOR→ENVIADA(=cerrada), strengths/opportunities/comments, score) → `OwnershipAnswer` (value 1–4 o is_na). Los evaluadores ya **no** son un FK directo: se gestionan vía `OwnershipEvaluator` (ver abajo).
  - `OwnershipEvaluator` (migración `0002`): relación N:N entre evaluación y usuarios evaluadores. Campos: `evaluation`, `user`, `is_primary` (bool), `added_at`. Cualquier evaluador —primario o secundario— tiene los mismos permisos: editar respuestas, complementar Fortalezas/Oportunidades y cerrar. El colaborador gestiona la lista mientras la evaluación esté abierta.
  - `TalentSessionNote` (user×period): nota de Mesa de Talento — fortalezas/oportunidades/comentarios, `scenario_actual` (**FK nullable** a `ScenarioOption`, selección única desde 2026-08) y `scenario_s1`/`scenario_s2` (M2M, multi-select). `responsables` → `FeedbackResponsible` (N:N con `is_primary`) para la sesión de retroalimentación.
  - `ValueDeliveryEvaluation` (project×period, evaluator/validated_by, status BORRADOR→EN_VALIDACION→VALIDADA, criterios, score).
  - `ArenaImpactScore` (user×period, score, notes, captured_by).
  - `FinalScore` (materializado: pilares, final_score, band, is_complete).

- **learning (Arena Learn, spec 004):** `CourseRequest` (solicitud/registro de curso; `status` BORRADOR→EN_REVISION(+`current_stage` LEAD/DIRECCION/TALENTO)→AUTORIZADA→COMPLETADA→VALIDADA, o REQUIERE_AJUSTES/RECHAZADA/CANCELADA/NO_CONCLUIDA; `origin` SOLICITUD/REGISTRO_DIRECTO/HISTORICO; campos de pago solo informativos), `ApprovalStep` (bitácora inmutable), `CourseEvidence` (archivos en BD, máx. 4 MB; CERTIFICADO público, COMPROBANTE_FISCAL privado), `CourseReview`, `CatalogCourse`, `LearningSettings` (instrucciones fiscales). **Spec 006:** `CatalogCourse` describe lo propio de la plataforma: `kind` = tipo de aprendizaje (Estructurado/Certificación/Puntual/Contextual/Soft Skills/Evento) y `focus` = enfoque (Horizontal/Vertical), independientes; sin niveles, pilar ni áreas (las áreas se derivan de los planes publicados). `Tag` (etiquetas gestionables, M2M en curso y solicitud; "KO" la asigna la importación). `TrainingPlan` (área×año, BORRADOR/PUBLICADO/ARCHIVADO, `type_notes`) → `PlanCourse` (curso + niveles propios del plan + nota; la vista agrupa por tipo). `PersonalPlan`/`PersonalPlanItem` = Mi plan; su avance se deriva de `CourseRequest` (no guarda estado). Nuevos campos: `User.direct_lead` y `Area.director` (aprobadores).

## 5. Roles, permisos y reglas clave

> **Desde la spec 005 los permisos NO dependen del rol**: cada usuario tiene un **perfil** (`User.profile`, editable en Catálogos → Perfiles y permisos) y cada perfil concede, por permiso del catálogo (`apps/access/registry.py`), un alcance jerárquico: Sin acceso < Propio < Asignado < Su área < Todos. Toda vista lleva `@requires("clave")`; `apps/core/tests/test_access_coverage.py` falla si una ruta no está mapeada. `permissions.py` es una fachada sobre la matriz (+ relación). Sin perfil → el sugerido por rol/nivel. El nivel LEAD sigue definiendo cuestionario/ponderación y la evaluación transversal, pero ya no permisos. Perfiles semilla = "deber ser" (`apps/access/seed.py`); correcciones vs. el comportamiento anterior en `apps/access/legacy.py::EXPECTED_CHANGES`.

- **Roles:** Colaborador, Talento (admin), Director. **Lead** se deriva del nivel (LEAD). **Evaluador** se deriva de ser `validator` de alguna evaluación (no del liderazgo).
- **Visibilidad** (`core/services/permissions.py`): colaborador → solo él; lead → su área; Talento/Director/superuser → todos. Filtrado a nivel queryset.
- **Escala** (RN-03): 1 No cumple · 2 Cumple parcial · 3 Cumple · 4 Excede · N/A (se excluye del promedio).
- **Ponderación por nivel** (RN-19): JR 60/20/20 · MID 50/25/25 · SNR 40/30/30 · LEAD 30/35/35 (Ownership/EV/Impacto).
- **Bandas** (RN-20): ≥3.50 Excede · 3.00–3.49 Cumple · 2.00–2.99 Cumple parcial · <2.00 No cumple.

- **Excepción acotada a RN-14 (Arena Learn):** la ficha pública y la sección Arena Learn de cualquier persona son visibles para todo usuario autenticado (`permissions.can_view_learning_profile`). Costo, pago, justificación, comprobante y bitácora solo para dueño, aprobadores, Talento y Dirección (`can_view_course_private`). `visible_users` no cambia.

## 6. Flujos principales
- **Ownership:** el colaborador inicia su evaluación y **elige evaluador** (cualquiera de Arena) → captura respuestas (autosave, promedio en vivo). El **evaluador** entra a *Validación de Ownership*, complementa **Fortalezas/Oportunidades/Comentarios** y hace **Guardar y cerrar** (modal de confirmación) → queda **inmutable** y se calcula el score. El evaluado puede cambiar de evaluador solo mientras esté abierta. Vistas **Ver** y **Editar** separadas. **Reapertura (RN-06):** solo Talento/admin puede **Reabrir** una evaluación cerrada (botón con modal en la vista) → vuelve a borrador y recalcula la final.
- **Entrega de Valor:** el **líder del proyecto** captura (criterio de tiempo según FINITO/INDEFINIDO) → **Director** valida o regresa con comentario → recalcula finales del equipo.
- **Impacto Arena:** **Talento** captura en tabla con **autoguardado por campo** (carga los datos de la BD; guarda calificación/nota al salir del campo; indicador por fila) → recalcula finales. Mismo patrón que el autosave de Ownership.
- **Arena Learn:** el colaborador solicita un curso (catálogo o nuevo) → Lead directo (o cualquier Lead del área) → Director del área (o cualquier Director) → Talento; se omiten las etapas donde el solicitante sería su propio aprobador. Regresar exige comentario y al reenviar reanuda en esa etapa. Autorizado: registra modalidad/estado de pago (no se gestiona). Cierre: evidencia + reseña obligatorias; un curso autorizado sin cerrar bloquea nuevas solicitudes (o se marca No concluido). Talento valida evidencia. Lógica en `core/services/learning_flow.py`; rutas bajo `/arena-learn/`.
- **Arena Learn · planes (spec 006):** Talento publica un plan por área y año (`/arena-learn/planes/`); el colaborador agrega cursos a **Mi plan** (`/arena-learn/mi-plan/`) y los inicia con "Solicitar autorización" (flujo de 004) o "Empezar" (sin costo); su Lead (reportes directos), Dirección y Talento ven su plan y el **Avance de planes** con exporte. Etiquetas administrables en `/arena-learn/etiquetas/`. Servicios: `learning_tags.py`, `learning_plans.py`, `learning_import.py`. Comandos: `reset_learning_data --before AAAA-MM-DD [--confirm]` e `import_learning_plans [--dry-run]` (carga `apps/learning/data/planes_2026.json`, armado con `scripts/extract_plans_html.py` + `scripts/build_plans_json.py`).
- **Calificación final:** `FinalScore` materializado; se recalcula al validar EV / guardar Impacto / abrir resultados.

## 7. Capa de servicios (`apps/core/services/`)
`scoring.py` (promedios, ponderación, bandas) · `permissions.py` (visibilidad/capacidades) · `ownership_flow.py` (crear/cerrar; `add_evaluator`/`remove_evaluator`/`set_primary_evaluator`; `sync_evaluation_template` — solo en edición, periodo ABIERTO, evaluación nunca enviada y cambio real de área/nivel; una versión nueva del mismo puesto nunca mueve evaluaciones existentes) · `value_delivery_flow.py` · `final_flow.py` (recálculo materializado) · `questionnaire_editor.py` (versionado; publicar valida reactivos/títulos únicos/escala) · `questionnaire_import.py` (carga de versiones desde YAML). **Toda la lógica vive aquí, no en vistas/plantillas.** 168 pruebas en `apps/core/tests/`.

## 8. Pantallas por rol (URLs)
- **Todos:** `/` Mi tablero (= informe de resultados), `/cuenta/perfil/` (foto + contraseña, en tabs), `/ayuda/` (tabs por rol + “El modelo”). Campana = pendientes.
- **Colaborador:** `/evaluaciones/ownership/` (lista) → iniciar (elige evaluador) → editar/ver.
- **Evaluador:** `/evaluaciones/ownership/validacion/` (solo si tiene validaciones asignadas).
- **Líder:** `/evaluaciones/entrega-valor/` (captura).
- **Director:** `/evaluaciones/entrega-valor/validar/`, `/mesa-talento/`, `/escenario-actual/`.
- **Talento (admin) y Director:** **Escenario Actual** (`/escenario-actual/`, tablero drag-and-drop con SortableJS — mueve gente entre valores de Escenario Actual, filtros de Área/Nivel en cliente).
- **Talento (admin):** Impacto Arena (`/evaluaciones/impacto-arena/`, autoguardado), **reabrir** evaluaciones de Ownership cerradas (botón en la vista), Avance (`/avance-periodo/`, con botón **Exportar Excel** de calificaciones + escenarios), **Mesa de Talento** (`/mesa-talento/`, con buscador/paginación; “Ver” abre informe en nueva pestaña), **Usuarios** (`/cuenta/usuarios/` lista+asignación masiva con búsqueda; botón **”Resetear”** por fila para restablecer contraseña a `Arena2026!` vía htmx sin recargar, activa `must_change_password`; POST `/cuenta/usuarios/<pk>/reset-password/`; `/cuenta/usuarios/nuevo/` alta), **Proyectos** (`/catalogo/proyectos/` + alta/edición + equipo), **Periodos** (`/catalogo/periodos/` + `/catalogo/periodos/nuevo/`), **Cuestionarios** (`/cuestionarios/admin/` editar/versionar). Estas últimas 5 (Cuestionarios/Usuarios/Escenarios/Periodos/Ponderaciones) viven agrupadas en un folder colapsable "Catálogos" en el sidebar.
- **Todos:** `/arena-learn/` (Mis cursos, Catálogo, Personas, Por aprobar si aplica). **Talento y Director:** `/arena-learn/seguimiento/` (tablero + Excel). **Talento:** catálogo, carga histórica, instrucciones fiscales, `/catalogo/areas/` (Director por área) y columna "Lead directo" en Usuarios.
- **Todos (según su relación con cada nota):** `/retroalimentacion/` — 3 secciones dinámicas (Doy · Principal, Asisto · Secundario, Recibo retroalimentación); el detalle (`/retroalimentacion/<pk>/`) es editable solo por responsables/Talento, y de solo lectura para quien recibe la retro.

## 9. Seed y comandos (`manage.py`)
- `seed_all` = `seed_superuser` + `seed_catalogs` + `seed_users` + `seed_questionnaires` (v1; no toca puestos con versión posterior) + `import_questionnaire_version` 2027 publicada (+ `seed_demo` con `--demo`).
- `import_csv_users [--skip-password]` — crea/actualiza usuarios desde `docs/Modelos/usuarios.csv` (deduce área/nivel del puesto, fija contraseña, `must_change_password=False`). Con `--skip-password`, actualiza solo área/nivel/rol sin tocar contraseñas ni fotos de usuarios existentes (útil para restaurar datos).
- `import_projects [--path xlsx] [--dry-run]` — lee hoja **'Proyectos Dueños'** del xlsx de Talento; idempotente por nombre; crea/actualiza lead, responsable, kickoff, target_close, status, duration_type. Crea usuarios faltantes (3 predefinidos en `imports.py`).
- `import_memberships [--path xlsx] [--dry-run]` — lee hoja **'HC Total'** del xlsx; **cada fila = una persona**, columnas `Proyecto N` = sus proyectos (columnas `Evaluador N` se ignoran). Sincroniza: crea membresías faltantes **y elimina** las que ya no están en el xlsx. Idempotente. La clave de matching es el correo (strip para tolerar espacios/`\xa0`).
- `require_password_change --all [--temp-password X] [--clear]` — switch de cambio de contraseña forzado.
- `send_pending_reminders [--dry-run]` — correos de pendientes (agendable).

## 10. Despliegue (producción)
Desplegado en **Vercel** (entrypoint `api/wsgi.py`, builder Django, sin `vercel.json`) + **Neon Postgres**. Repo `github.com/eduardoayalasoto/ArenaMesasDeTalento` (push a `main` → auto‑deploy). Estáticos por WhiteNoise (`WHITENOISE_USE_FINDERS`, sin `collectstatic`). La app lee `DATABASE_URL` (o cae a `POSTGRES_URL`).

➡️ **Variables de entorno, migraciones y respaldos/restauración: ver `Deploy_Vercel.md`** (y `.env.vercel`). No se duplican aquí para evitar inconsistencias.

## 11. Peculiaridades del entorno (no obvias)
- **No hay Node/npm.** Tailwind se compila con `tailwindcss.exe` (standalone). `build_css.ps1` borra `static/css` antes de compilar (bug EEXIST en OneDrive). El `<link>` del CSS lleva `?v={{ asset_version }}` (mtime) para cache-busting.
- **Consola Windows = cp1252:** evitar glifos no-latin en salidas; correr con `PYTHONIOENCODING=utf-8`.
- **Plantillas no recargan en caliente** → reiniciar runserver tras editar templates.
- **Fuentes:** Lato (cuerpo) + Ubuntu (títulos, clase `font-display`). Tema **azul marino** (token `arena`).
- **Foto:** obligatoria (middleware `PhotoRequiredMiddleware`); se procesa a 400×400 y se **guarda en la BD** (`User.photo_data`, porque el FS de Vercel es de solo lectura), servida en `/cuenta/foto/<id>/`; sin foto → icono Lucide.

## 12. Estado actual
- **Fases 0–7 funcionales y desplegadas** (Vercel + Neon). **65 usuarios reales** (todos `Arena2026!`, sin cambio forzado; 3 altas el 2026-06-12: cpalacio@, crodriguez@, arturo.carranza@), 2 directores (Héctor, Óscar), 17 cuestionarios/419 preguntas, periodo 2026-S1 ABIERTO. En **pruebas con Talento**.
- **17 proyectos y 71 membresías** importados y sincronizados desde `docs/Modelos/Quien evalua a quien Analítica 1er S 2026.xlsx` (2026-06-12). Modelo `Project` ampliado con responsable, kickoff, target_close, status (editables en la pantalla de proyecto). Fuente canónica de membresías: hoja **'HC Total'** del xlsx (columnas `Proyecto N`).
- **Ownership multi-evaluador (2026-06-16):** modelo `OwnershipEvaluator` (migración `0002`); el colaborador puede agregar evaluadores primario y secundarios. Correos eliminados. 168 pruebas en verde.
- **Sync de template Ownership (2026-06-16):** si el colaborador cambió de área/nivel después de iniciar su evaluación en BORRADOR, al entrar se detecta el desajuste, se actualiza el template y se limpian respuestas previas (aviso visible). Solo aplica a borradores.
- **Bug crítico corregido (2026-06-17):** la vista masiva de usuarios (`/cuenta/usuarios/`) borraba área y nivel de todos los usuarios si se guardaba con un filtro activo (porque el loop del POST cubría todos los usuarios, no solo los visibles). Fix: el loop ahora omite usuarios cuyo campo no llegó en el POST.
- **Reset de contraseña desde Usuarios (2026-06-17):** botón "Resetear" por fila en `/cuenta/usuarios/`; restablece a `Arena2026!` y activa `must_change_password`; responde como fragment htmx (sin recarga).
- **Pendiente/opcional:** compilar Tailwind en el build de Vercel (hoy se versiona el CSS); recordatorios agendados (Cron); migrar fotos a almacenamiento de objetos si crecen mucho (hoy en BD).
- **Sesión 2026-08-10:** folder "Catálogos" en el sidebar; valor de `ScenarioOption.order` invertido (mayor = mejor); tablero drag-and-drop "Escenario Actual" (Talento+Director, SortableJS vendorizado); `TalentSessionNote.scenario_actual` migrado de M2M a FK (selección única; S+1/S+2 siguen M2M); miniaturas de foto (64×64, `photo_thumb_data`) para que el tablero cargue rápido; Retroalimentación rediseñada en 3 secciones dinámicas con permiso de solo-lectura para quien recibe la retro; exporte de calificaciones migrado de CSV a `.xlsx` real (openpyxl) con columnas numéricas de Escenario Actual/S+1/S+2. Detalle completo en `docs/historico/contexto-2026-08-10.md`.

## Actualización 2026-S2 (2026-10-28)

- Fuente: *Evaluadores por colaborador.ods* (Talento, 122 renglones colaborador × proyecto con actividad entre 01/07 y 31/12/2026).
- **Área nueva `CONS` — Consultoría** (13 personas; Natalia Peña y Carlos Alejandro Rodríguez Ochoa = Lead, Carolina Palacio = Snr, resto Jr por definir). **Sin cuestionario de Ownership por decisión del usuario**: sus integrantes no inician evaluación de Ownership.
- Ana Paula Badelt = Producto/Mid; Alexis Noé Muñoz Chávez = Ingeniería de Datos/Jr.
- 13 altas (11 de Consultoría + Ana Paula y Alexis) con correo `nombre.apellido@arena-analytics.com` (por confirmar) y cambio de contraseña obligatorio en el primer ingreso.
- Proyectos: 9 nuevos (Distribution Agreements, RGM Ops, Migración 360 a 720 Fase 2, LATAM Product Intelligence Registry, Infra Optimización de Transporte, Naming Descriptions & Wiki Hub, Naseda, Ragasa, Fondo Semillas); fechas de inicio/fin del archivo; equipos = personas del archivo. Cerrados los 8 sin actividad en S2.
- Proyectos que terminaron **dentro** de S2 (MSI, OBPPC, Migración 360 a 720, Rodin, Fondo Semillas, Naming) siguen activos para que se evalúen en 2026-S2; muestran "Terminó el …". **Cerrarlos al cerrar 2026-S2.**
- "Mis evaluaciones": las evaluaciones de un periodo siempre se listan (histórico consultable) aunque el proyecto esté cerrado; solo el periodo abierto ofrece proyectos vigentes para iniciar (`ownership_flow.ownership_cards`).
- Evaluadores 1–5 del archivo: informativos; el colaborador los sigue eligiendo al iniciar su cuestionario.


## Actualización spec 008 — Ownership ponderado por categorías (2026-11-12)

- El pilar Ownership se calcula **ponderado por categorías para todas las áreas**; Analítica queda en «General» al 100% (resultados idénticos). El motor de la calificación final no cambió.
- Editor de cuestionarios: categorías y pesos con total en vivo; no se guarda ni publica si no suma 100.0% (también en servidor e importación).
- **Consultoría (área CONS) ya tiene Ownership:** 4 cuestionarios v1 (Analista, Consultor, Consultor Sr, Gerente) cargados desde `docs/Matrices/Matriz de Competencias y Pesos por Puesto v1.1.xlsx` con `scripts/matriz_consultoria_to_yaml.py` → `fixtures/questionnaires/cons/CONS.yaml` → `import_questionnaire_version --dir fixtures/questionnaires/cons --target-version 1 [--publish]`. Categorías: Delivery al cliente, Desarrollo de producto, Herramientas de gestión y Actitud y persona. Se publican con el VOBO de Dirección de Consultoría (matriz v1.1 pendiente).
- Backlog documentado en `specs/008-ownership-ponderado-categorias/spec.md`: 360 al Gerente (009), seguimiento semestral (010), compuerta de Fundamentals (011), vertical, C1–C10, Odoo; y «Por confirmar con Analítica».

## Actualización spec 012 — Impacto Arena: asistencia a la Junta Semanal (2026-12)
- **App `apps/arena_impact/`** (modelos, formularios, vistas, prompts) + servicios `apps/core/services/arena_attendance_{parsers,matching,ai,ai_config,engine,import,matrix,params,review}.py`. Rutas bajo `impacto-arena/`; solo Talento (`arena_attendance.manage` / `.view`, migración `access/0007`).
- **Flujo:** Talento corre los prompts de Teams (Centro de ayuda → «Impacto Arena: asistencia»), sube los dos `.md` en «Cargar asistencia» (valida → carga → procesa por lotes con htmx, reanudable e idempotente por huella), revisa lo dudoso y consulta la **Matriz de asistencia** (filtros periodo/área/equipo=Proyecto/persona; CSV).
- **Motor determinista** (la IA nunca decide estados): sesiones de la serie por día y hora, referencia `mayor permanencia`, tabla de estados (presente ≥75 %, falta <25 %), avisos válidos hasta la hora programada + margen (10 min), tasa = Σ crédito / denominador y score sugerido lineal `1 + 3 × tasa` (suposición editable). El ajuste manual con motivo sobrevive a los recálculos.
- **IA (Haiku, `claude-haiku-5-5`)** solo interpreta justificaciones: recibe el catálogo de colaboradores y proyectos con miembros; el código valida ids, expande proyectos con membresía vigente y el Cliente nunca expande personas. Sin clave o con la API caída, la asistencia funciona y los avisos quedan «por interpretar» (reintentar / captura manual).
- **Horario de la serie (CDMX) en Configuración:** días, hora de inicio/fin y «tolerancia del horario» (% de la duración, 10 % por omisión). `engine.in_series` exige el día y que la sesión no anticipe el inicio ni extienda el fin más que la tolerancia. Al cambiarlo, `reclassify_sessions` re-evalúa las sesiones de estado automático. Sesiones de ≤ 1 min o 1 solo asistente se ignoran solas (CANCELLED con nota); las «fuera de serie» no son pendientes (solo una lista plegada en Revisión). En Revisión, los avisos llevan radios Aceptar/Rechazar (guardan al cambiar) y un Guardar final que confirma el resto.
- **Clave y modelo de la IA se capturan en «Administración → Configuración»** (clave cifrada con Fernet derivada de `SECRET_KEY`, solo escritura; se muestran únicamente los últimos 4). Si el panel está vacío se usa `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` del entorno. Es la misma clave que usa arena-crm; nunca va en el repo. Cambiar `SECRET_KEY` obliga a volver a capturarla.
- **Parámetros versionados** (`ImpactParameterSet`): cada cambio crea versión con vista previa de celdas afectadas; los periodos CERRADOS no se recalculan. «Usar» en Impacto Arena escribe `ArenaImpactScore` con nota y recalcula `FinalScore`.
- **Despliegue:** migraciones `arena_impact 0001–0003` y `access 0007` a Neon (URL directa) antes del push; Vercel no migra. Límite de 4.5 MB por petición (archivos ≤ 1 MB). Comando: `manage.py arena_attendance_recompute [--period X] [--purge]`.
