# Research — Spec 013

Todas las decisiones de producto vienen del dueño (2026-12-08); aquí solo se registran las decisiones técnicas y sus alternativas.

## R1. ¿Tabla nueva de «Reunión» o generalizar `MeetingSeries`?
- **Decisión**: generalizar `MeetingSeries` (se conserva la tabla y los `id`); la UI la llama «Reunión».
- **Por qué**: `MeetingSession`, `ImportBatch` y el motor ya cuelgan de ella; migrar una FK por tabla nueva obliga a mover sesiones, lotes y justificaciones en producción.
- **Alternativas**: tabla `Meeting` nueva con copia de datos (rechazada: riesgo y trabajo sin beneficio); renombrar la tabla (rechazada: migración destructiva innecesaria).

## R2. Dónde viven las reglas propias de cada reunión
- **Decisión**: `MeetingSeries.rules` (JSON validado por un formulario) con solo los campos que sobrescriben: `present_threshold_pct`, `absent_threshold_pct`, `partial_credit`, `min_session_min`, `min_attendees`, `fault_bands`. El resto sale del `ImpactParameterSet` vigente (global, versionado).
- **Por qué**: «todas las reuniones configurables» sin duplicar los ~20 parámetros globales; coincide con la decisión del dueño de que Configuración sigue siendo la base.
- **Alternativas**: un `ImpactParameterSet` por reunión (rechazada: versiona 20 campos por reunión); columnas por campo (rechazada: rígido al agregar reglas).

## R3. Calificación por reunión
- **Decisión**: `faltas = Σ (1 − crédito)` sobre `SessionOutcome` de sesiones `HELD` con `counts=True` dentro de la ventana de la persona (`max(inicio del periodo, ingreso)` a `min(fin del periodo, baja)`); bandas `[[máx_faltas, calificación], …]`, por defecto `[[0,4],[1,3],[2,2],[null,1]]`; se toma la primera banda con `máx ≥ faltas`.
- **Por qué**: reutiliza las reglas de celda (permanencia, parciales, justificaciones, Time Off) sin reescribirlas y reproduce el criterio del Excel (0/1/2/3+ faltas); un parcial = media falta cae en la banda de «1 falta».
- **Alternativas**: tasa de asistencia lineal (método actual: se conserva solo como `legacy` para periodos cerrados); contar solo faltas completas (rechazada: ignora parciales que el dueño ya configuró).

## R4. Combinación y renormalización
- **Decisión**: `calculada = Σ(w_i · s_i) / Σ(w_i)` sobre reuniones con `w_i > 0` y calificación disponible; redondeo `ROUND_HALF_UP` a 2 decimales al final; sin datos → estado «Revisar», sin `calculada`.
- **Por qué**: es el «promedio de los que aplican» del Excel, pero ponderado.

## R5. Fecha de ingreso y baja
- **Decisión**: `expected_users(params, day, meeting)` filtra por `hire_date ≤ día` (o nulo), baja (`inactive_since > día` o activo) y por peso del área > 0 para esa reunión en el esquema del periodo del día. La ventana del cálculo usa las mismas fechas.
- **Por qué**: ya está implementado el filtro de ingreso/baja; solo falta el filtro por peso.

## R6. Esquema y congelado
- **Decisión**: un `ImpactScheme` por periodo (OneToOne), editable mientras el periodo no esté cerrado; al cerrar, `status=FROZEN` con instantánea JSON (pesos, reglas de reuniones y versión de parámetros). Gancho en el flujo de cierre de periodo.
- **Alternativas**: versionar por cada cambio (rechazada: complejidad sin necesidad, el periodo abierto se recalcula entero).

## R7. Publicación
- **Decisión**: botón masivo por periodo con vista previa; escribe `ArenaImpactScore.score = final`, sustituye la línea automática en `notes`, llama a `final_flow.recompute_final_score`; excluye personas en estado «Revisar» salvo confirmación explícita por persona.
- **Por qué**: el dueño pidió revisar antes de que se refleje en Evaluaciones; evita publicar bajas sin revisar.

## R8. Prompts y encabezado por reunión
- **Decisión**: plantillas con `{{reunion}}`, `{{clave}}` y `{{chat}}`; el `.md` de salida lleva dos bullets nuevos en el encabezado: `**Reunión:**` y `**Clave:**`. Validación: clave distinta → error duro; sin clave → aviso y se usa la elegida.
- **Por qué**: el dueño lo pidió (el prompt aclara la reunión); `_parse_header` ya lee bullets `**x:**`.

## R9. Be Arena Online
- **Decisión**: reunión `kind=EVENT` con una `event_date`; el mismo parser de asistencia de Teams; sus sesiones pueden ser varias (reconexiones se fusionan por persona por la unicidad `(sesión, nombre normalizado)` ya existente).
- **Por qué**: el dueño confirmó que el archivo es idéntico al de una junta de Teams.

## R10. Time Off de Odoo
- **Decisión**: el lote `TIME_OFF` pasa a ser transversal: se aplica a las sesiones `HELD` de todas las reuniones activas con día dentro de la vacación aprobada (hoy está ligado a una serie).
- **Riesgo**: `ImportBatch.series` es obligatorio; se ata a la reunión principal («Junta Semanal») y la aplicación itera todas las reuniones.

## R11. Qué pasa con `AttendanceScore`
- **Decisión**: se conserva un release como respaldo y fuente de los resultados `LEGACY`; se marca como deprecado.

## R12. Controles de calidad adoptados (audit)
- Backend: servicios con `transaction.atomic`, forms para todo POST, sin N+1 (prueba de número de consultas), unicidades que garantizan idempotencia, bitácora (`simple_history`) en todas las entidades editables.
- Frontend: componentes canónicos, htmx con `hx-indicator` + toast, sin `fetch` en Alpine, diálogos = drawer (CRUD) o modal (acción corta), íconos sin texto en acciones de fila, contraste AA, estados vacío/carga/error.
- Seguridad: `@login_required` + `@requires`, fail-closed, CSRF en todos los POST, validación en servidor de la suma 100 % y del tope de ajuste, sin datos sensibles en URLs.
