# Research — Spec 012 (Impacto Arena: asistencia y justificaciones)

Todas las incógnitas del contexto técnico quedaron resueltas aquí. Cada decisión: **qué**, **por qué**, **alternativas**.

## R1. Dónde vive el código
- **Decisión:** app nueva `apps/arena_impact` (modelos, formularios, vistas, plantillas) + servicios en `apps/core/services/arena_attendance_*.py`.
- **Por qué:** la Constitución II pide la lógica en `apps/core/services/`; el motor tiene su propio ciclo de vida (cargas, revisión, parámetros) y no debe mezclarse con los tres pilares de `evaluations`.
- **Alternativas:** ampliar `apps/evaluations` (mezcla responsabilidades, modelos ya grandes); app con `services.py` propio (contradice la convención de este proyecto, que no es ArenaOps).

## R2. Cliente de Anthropic y configuración del modelo
- **Decisión:** SDK oficial `anthropic` 1.x (basado en `httpx2`), modelo `claude-haiku-5-5` (`settings.ANTHROPIC_MODEL`), **salida estructurada** con `output_config={"format": {...JSON Schema...}}` (o `client.messages.parse`), `max_tokens` ≈ 16 000 sin streaming (lotes pequeños), `output_config.effort` explícito (`"low"` para esta tarea de extracción; el valor por defecto de Haiku 5.5 es `medium`), SDK `max_retries=2` + un reintento propio sobre errores de esquema.
- **Hallazgo que corrige el spec:** en Haiku 5.5 **`temperature`, `top_p` y `top_k` con valores no predeterminados devuelven 400**; por eso el «temperatura 0» del spec original **no se usa**. La reproducibilidad viene de: esquema estricto, caché por hash (fila + versión del catálogo + versión del prompt) y validación en código.
- **Por qué Haiku:** el costo es marginal ($0.10 / $0.50 por millón de tokens) y la tarea es extracción con catálogo; contexto de 1 M tokens sobra para ~80 personas + proyectos con miembros.
- **Manejo de fallos:** `stop_reason == "refusal"`, `max_tokens`, JSON inválido, 429/5xx tras reintentos y falta de clave → el lote queda **«por interpretar»** y reanudable (E24/E19); nunca se guarda salida sin validar. Haiku 5.5 **no** tiene reintento server-side de rechazos (no se configura `fallbacks`).
- **Alternativas:** forzar `tool_choice` (no aplica a Haiku 5.5 de forma garantizada y es frágil entre modelos); `requests`/`httpx` directo (la guía exige el SDK oficial); Sonnet/Opus (sin beneficio medible para extracción simple y mayor costo).

## R3. Origen de la clave de API
- **Decisión:** variable de entorno `ANTHROPIC_API_KEY` (local en `.env`, que está ignorado por git; Vercel en variables del proyecto). Es **la misma clave que usa arena-crm**, según el usuario. **Al implementar**: buscarla primero en los `.md`/`.env` locales del CRM (solo lectura); si hiciera falta, una consulta de solo lectura a la BD del CRM (el usuario la autorizó expresamente). Se copia al entorno **sin imprimirla, sin guardarla en el repo y sin registrarla en logs**.
- **Por qué:** Constitución VI (credenciales fuera del repo); evita duplicar facturación y trámites.
- **Riesgo anotado:** clave compartida entre sistemas = facturación y rotación conjuntas; debe quedar registrado en `docs/CONTEXTO_Sistema.md`.
- **Alternativas:** clave nueva dedicada (más limpia, pero el usuario pidió reutilizar).

## R4. Procesamiento serverless por lotes
- **Decisión:** `ImportBatch` con `status` y `cursor`; la pantalla de progreso hace `hx-post` periódico a `procesar` y cada petición procesa **un lote** (≈ 25 avisos o un bloque de sesiones) dentro de `transaction.atomic`, devolviendo el parcial de progreso. Cerrar la pestaña no pierde nada: al volver se reanuda.
- **Por qué:** Vercel no tiene worker persistente; así se respetan los límites de duración y de 4.5 MB por petición (un semestre de `.md` pesa decenas de KB).
- **Alternativas:** cola externa/Cron (infra nueva y sin necesidad por la frecuencia de uso); una sola petición larga (frágil).

## R5. Análisis de los `.md`
- **Decisión:** analizador propio y estricto (sin dependencias): encabezado `# Asistencia|Justificaciones · <chat>`, viñetas de metadatos, una tabla Markdown localizada por **nombres de columna** (no por posición), sección `## Notas` conservada como texto. Columnas opcionales (`Enviado`, `Texto original`) toleradas; filas «Sin avisos…» válidas. Errores con número de línea y causa.
- **Por qué:** los archivos los produce un LLM del navegador: hay que validar fuerte y rechazar **antes** de guardar (E1).
- **Alternativas:** librerías de Markdown (no aportan en tablas simples y esconden errores de línea).

## R6. Coincidencia de nombres
- **Decisión:** normalización con `unicodedata` (NFKD, sin acentos, minúsculas, espacios), alias confirmados primero, nombre completo exacto, **subconjunto de palabras con candidato único**; el resto va a la IA o a «Por asignar». Verificado con datos reales: los 12 nombres del reporte coinciden (acentos y apellido faltante).
- **Por qué:** simple, auditable y suficiente; la ambigüedad real («Alex Ruiz») se resuelve con confirmación única y alias.
- **Alternativas:** distancia de edición/`rapidfuzz` (más falsos positivos entre homónimos; dependencia nueva).

## R7. Motor de cálculo
- **Decisión:** funciones puras en `arena_attendance_engine.py` (entrada: sesión, registros, avisos válidos, parámetros; salida: estados y crédito) y escritura idempotente de `SessionOutcome` por (sesión, persona). Recalcular = volver a correr; los **ajustes manuales** se guardan aparte y siempre ganan. Referencia de duración `mayor_permanencia` por defecto (corrige el 27/11: 11 de 11 personas dejan de caer a PARCIAL/FALTA).
- **Por qué:** determinista, testeable por tabla de §7.3 del spec, y recalculable al cambiar parámetros.

## R8. Parámetros versionados
- **Decisión:** `ImpactParameterSet` con valores en JSON validado por un `dataclass`/Form, `effective_from`, quién y cuándo; cada celda guarda `params_version`. La vista previa de impacto recalcula en memoria y cuenta diferencias sin escribir. Periodos CERRADOS no se recalculan salvo acción explícita (specs 002/003; permiso `period.closed.correct` con motivo).
- **Por qué:** D4 (todo configurable) + auditoría + Constitución III.

## R9. Permisos, menú y ayuda
- **Decisión:** dos claves nuevas (`arena_attendance.manage`, `arena_attendance.view`) en el módulo «Impacto Arena» (se agrega a `MODULES`); fila en `seed.py`/`legacy.py` y **migración de datos `0007`** que concede solo a Talento (calco de `0006_three_sixty_grants`). Menú: carpeta «Impacto Arena» en `navigation.py` con «Calificación» (la actual), «Asistencia y justificaciones», «Matriz de asistencia» y «Parámetros». Ayuda: pestaña `impacto_arena` en `help_center.build` visible con `arena_attendance.manage`, plantilla `templates/help/_tab_impacto_arena.html` con pasos, ejemplo de formato y **botón Copiar** (Alpine solo para el estado local; el prompt viene del servidor, sin `fetch`).
- **Por qué:** patrón ya usado en specs 005/010/011.

## R10. Matriz y filtros
- **Decisión:** vista GET con filtros (`periodo`, `area`=Departamento, `equipo`=Proyecto, `persona`, `motivo`, `estado`), tabla renderizada en servidor y actualizada con htmx (`hx-get` al `_matrix_table.html`); celdas con ícono de estado y tooltip; modal de detalle (`_modal`) con ajuste manual; exportación CSV con los mismos filtros. Consultas agrupadas (`select_related`, un solo `SessionOutcome` por rango). «Área» = `Department`; «Equipo» filtra por `ProjectMembership` **vigente en la fecha de cada sesión**.
- **Alternativas:** SPA/JSON (prohibido por reglas del proyecto).

## R11. Zona horaria y fechas
- **Decisión:** los archivos traen horas locales CDMX; se interpretan con `zoneinfo("America/Mexico_City")` y se guardan con zona. Verificar `TIME_ZONE`/`USE_TZ` en `settings.py` al implementar.
- **Por qué:** E27; sin esto, el margen de 10 min se rompe en cambios de horario.

## R12. Estrategia de pruebas
- **Decisión:** interfaz `Interpreter` inyectable (producción = Anthropic; pruebas = doble con respuestas fijas). Cada fila de la tabla §7.3, cada borde (74.9/75, 24.9/25, 10:10/10:12) y cada caso E-xx del README de `fixtures/`. Usuarios de fábrica con nombres anonimizados (los archivos reales de `fixtures/` son para prueba manual). Una prueba de humo **manual** opcional contra la API real (no corre en CI).
- **Por qué:** Constitución V; cero red y cero costo en CI.

## R13. Retención y privacidad
- **Decisión:** parámetro `purgar_archivos_al_cerrar` (por defecto sí): al cerrar el periodo se vacía `ImportBatch.contenido` y `Justification.texto_original`, conservando celdas y avisos estructurados. A Anthropic solo viajan filas de avisos, nombres de colaboradores y de proyectos con sus miembros, y alias confirmados; se avisa en la pantalla de carga.

## R14. Integración con la pantalla de Impacto Arena existente
- **Decisión:** en `evaluations:arena_impact` se agrega una columna «Asistencia sugerida» (de `AttendanceScore`) con botón **Usar** (formulario `hx-post`) que escribe `ArenaImpactScore.score` + línea en `notes` (fuente, periodo, versión de parámetros) y llama `final_flow.recompute_final_score`. Deshabilitado si el periodo está CERRADO. Hoy esa lista solo incluye `role="COLABORADOR"`; **la asistencia sí cuenta a todos (D6)** pero el score sugerido solo se ofrece donde existe la captura.
- **Pendiente de decisión menor:** si Directores/Talento deben tener Impacto Arena capturable (hoy no lo tienen). Se deja fuera de v1.

## R15. Cuentas excluidas
- **Decisión:** `usuarios_excluidos` en parámetros, precargado por la migración `0002_seed_series_and_parameters` buscando por nombre las 3 cuentas técnicas/de prueba detectadas; si alguna no existe, se omite sin error. Editable en pantalla.
