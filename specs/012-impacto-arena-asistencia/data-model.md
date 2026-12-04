# Data Model — Spec 012

Esquema `"talento-app"`. Todas las tablas son **nuevas** (migración aditiva). `HistoricalRecords` (django-simple-history) en las
marcadas con ⏱. Tipos en notación Django. «FK→» = ForeignKey.

## Entidades

### MeetingSeries
| Campo | Tipo | Notas |
|---|---|---|
| name | Char(120) | «Junta Semanal Arena Analytics» |
| attendance_chat | Char(160) | nombre del chat de la reunión (cabecera del archivo de asistencia), normalizado para comparar |
| justification_chat | Char(160) | nombre del chat de justificaciones («Justificaciones») |
| weekdays | JSON list[int] | 0=lunes … 4=viernes → `[4]` |
| start_time / end_time | Time | programada 10:00–11:00 |
| is_active | Bool | |
Único: `name`.

### ImportBatch ⏱
| Campo | Tipo | Notas |
|---|---|---|
| series | FK→MeetingSeries | elegida al cargar (o deducida del chat) |
| kind | Choice | `ATTENDANCE` / `JUSTIFICATIONS` |
| sha256 | Char(64) | del contenido; evita recarga idéntica |
| content | Text | el `.md` (purgable) |
| header | JSON | periodo, generado, zona, `Sesiones: N`, `Chat leído desde`, nombre del chat, notas |
| status | Choice | `VALIDATED` → `PROCESSING` → `DONE` / `DONE_WITH_PENDING` / `FAILED` |
| cursor | Int | siguiente lote por procesar |
| stats | JSON | nuevos/existentes/errores/advertencias |
| uploaded_by | FK→User | |
| created_at | DateTime | |
Índice: (`series`, `kind`, `sha256`).

### MeetingSession ⏱
| Campo | Tipo | Notas |
|---|---|---|
| series | FK→MeetingSeries | |
| date | Date | |
| reported_start / reported_end | Time | de la columna «Sesión» |
| duration_min | Int | «Duración sesión» |
| reference_min | Int | calculada por `referencia` (por defecto mayor permanencia) |
| state | Choice | `PENDING_REVIEW` / `HELD` / `CANCELLED` / `OUT_OF_SERIES` / `NO_DATA` |
| period | FK→EvaluationPeriod (null) | derivado de `date` |
| notes | Text | notas del archivo / de Talento |
| source_batch | FK→ImportBatch | |
Único: (`series`, `date`, `reported_start`).
Transiciones: `PENDING_REVIEW` → `HELD` \| `CANCELLED` (Talento); cualquier estado → `CANCELLED` (Talento, con motivo); `OUT_OF_SERIES` no cuenta salvo que Talento lo reclasifique.

### AttendanceRecord
| Campo | Tipo | Notas |
|---|---|---|
| session | FK→MeetingSession | |
| raw_name | Char(200) | tal cual el archivo |
| normalized_name | Char(200) | |
| is_external | Bool | «(externo)» |
| entered / left | Time | |
| minutes | Int | «Tiempo en junta» |
| connections | Int | |
| file_pct / file_hint | Int / Char | **solo informativos** (no se usan) |
| user | FK→User (null) | |
| match_status | Choice | `CONFIRMED` / `SUGGESTED` / `AMBIGUOUS` / `UNASSIGNED` / `EXTERNAL` |
Único: (`session`, `normalized_name`).

### PersonAlias / TeamAlias
`PersonAlias`: `alias_normalized` (único) → `user` FK; `confirmed_by`, `created_at`.
`TeamAlias`: `alias_normalized` (único) → `project` FK→catalog.Project; `confirmed_by`, `created_at`.

### Justification ⏱
| Campo | Tipo | Notas |
|---|---|---|
| batch | FK→ImportBatch | |
| row_hash | Char(64) único | hash de (fecha, enviado, avisa, justifica a, texto) |
| session_date | Date | «Fecha» |
| sent_at | DateTime (null) | «Enviado» (CDMX, con zona) |
| author_raw / author_user | Char / FK→User (null) | «Avisa» |
| covers_raw / team_raw / client_raw | Text | columnas originales |
| kind_raw / reason_raw | Char / Char | del prefijo y el motivo de «Justificación» |
| original_text | Text (purgable) | «Texto original» |
| ai_status | Choice | `PENDING` / `DONE` / `FAILED` / `MANUAL` |
| ai_raw | JSON | modelo, versión de prompt, tokens, respuesta validada |

### JustificationItem ⏱ (una por persona y sesión afectadas)
| Campo | Tipo | Notas |
|---|---|---|
| justification | FK→Justification | |
| user | FK→User | |
| session | FK→MeetingSession (null) | null si la fecha no cae en una sesión (→ POR_CONFIRMAR) |
| kind | Choice | `NO_ATTEND` / `LATE` / `LEAVE_EARLY` / `POSTERIOR` |
| reason | Choice | `CLIENT` / `TRAINING` / `PERSONAL` / `HEALTH` / `TIME_OFF` / `OTHER` |
| via | Choice | `PERSON` / `TEAM` / `SELF` (cómo quedó cubierta la persona) |
| project | FK→Project (null) | si entró por equipo |
| confidence | Decimal(3,2) | de la IA (1.00 si fue por regla/manual) |
| status | Choice | `ACCEPTED` / `TO_CONFIRM` / `REJECTED` / `LATE_NOTICE` |
| deadline_verified | Bool | false si falta `Enviado` |
| source | Choice | `AI` / `RULE` / `MANUAL` |
| decided_by / decided_at | FK→User / DateTime | |
| note | Text | |
Único: (`justification`, `user`, `session`).

### SessionOutcome ⏱ (celda de la matriz)
| Campo | Tipo | Notas |
|---|---|---|
| session | FK→MeetingSession | |
| user | FK→User | |
| state | Choice | `PRESENT` / `PARTIAL` / `PARTIAL_JUSTIFIED` / `ABSENCE_JUSTIFIED` / `ABSENT` / `NOT_APPLICABLE` |
| presence_pct | Decimal(5,1) | |
| credit | Decimal(3,2) | |
| counts | Bool | cuenta en el denominador |
| item | FK→JustificationItem (null) | aviso aplicado |
| flags | JSON | `{"unneeded_notice", "inconsistent", "reduced_precision", "unverified_deadline"}` |
| explanation | JSON | código + datos (minutos, referencia, umbrales) |
| override_state / override_reason / override_by | Choice / Text / FK→User | **gana siempre** si existe |
| params_version | FK→ImpactParameterSet | |
Único: (`session`, `user`). Índices: (`user`), (`session`, `state`).

### ImpactParameterSet ⏱
| Campo | Tipo | Notas |
|---|---|---|
| version | Int | autoincremental |
| values | JSON | ver «Parámetros» |
| effective_from | Date | |
| created_by / created_at | FK→User / DateTime | |
| note | Text | motivo del cambio |
Regla: una sola versión **vigente** (la de mayor `version` con `effective_from` ≤ hoy); los periodos cerrados conservan la versión con que se calcularon.

### AttendanceScore
| Campo | Tipo | Notas |
|---|---|---|
| user / period | FK→User / FK→EvaluationPeriod | único (`user`, `period`) |
| rate | Decimal(5,4) null | null = sin datos |
| suggested_score | Decimal(3,2) null | 1–4 |
| sessions_counted | Int | |
| small_sample | Bool | |
| params_version | FK→ImpactParameterSet | |
| computed_at | DateTime | |

## Parámetros (`ImpactParameterSet.values`, valores iniciales)
```json
{
  "present_threshold_pct": 75, "absent_threshold_pct": 25, "partial_credit": 0.5,
  "reference": "max_presence",            // | "session" | "scheduled"
  "series_window_min": 45, "min_session_min": 15, "min_attendees": 3,
  "notice_margin_min": 10, "missing_sent_at": "count_unverified",   // | "to_confirm" | "reject"
  "justified_treatment": "neutral",       // | "counts_as_attendance"
  "reasons": {"CLIENT": {"justifies": true, "cap": null}, "TRAINING": {...}, "PERSONAL": {...}, "HEALTH": {...}, "TIME_OFF": {...}, "OTHER": {...}},
  "third_party_justification": "leaders_only",   // | "anyone" | "always_confirm"
  "excluded_user_ids": [],
  "score_method": "linear",               // | "bands" (+ "bands": [[min_rate, score], ...])
  "min_sessions": 4, "min_ai_confidence": 0.80,
  "purge_files_on_close": true
}
```
Validación: umbrales 0–100 con `absent < present`; `partial_credit` 0–1; márgenes ≥ 0; bandas ordenadas y dentro de 1–4.

## Reglas de integridad
- Cargar el mismo `sha256` no crea otro `ImportBatch`; reprocesar filas existentes no duplica (`row_hash`, único de sesión/persona).
- `SessionOutcome` se **regenera** por sesión sin tocar `override_*`.
- Borrar un `ImportBatch` no se permite si alimenta periodos CERRADOS; se purga solo el contenido (`content`, `original_text`).
- Ningún modelo toca `evaluations.ArenaImpactScore` salvo la acción explícita «Usar» (servicio, con `transaction.atomic` + `FinalScore`).
