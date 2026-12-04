# Contrato — Interpretación de justificaciones con Haiku

Interfaz interna: `Interpreter.interpret(rows, catalog, session_dates, aliases) -> list[RowResult]`.
Producción: `AnthropicInterpreter` (`apps/core/services/arena_attendance_ai.py`). Pruebas: doble con respuestas fijas.

## Llamada (SDK `anthropic` 1.x)
- `model = settings.ANTHROPIC_MODEL` (`claude-haiku-5-5`); `max_tokens ≈ 16000`, sin streaming (lotes de ≈ 25 filas).
- **Sin** `temperature`/`top_p`/`top_k` (Haiku 5.5 devuelve 400 con valores no predeterminados).
- `output_config = {"effort": "low", "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}}`.
- `system` = `prompts/interpret_justifications_v1.md` (instrucciones fijas, español, sin datos del usuario).
- `messages[0].content` = bloques delimitados: `<catalogo>…</catalogo>` (datos), `<alias>…</alias>`, `<fechas_de_sesion>…</fechas_de_sesion>`,
  `<avisos>…</avisos>` (**no confiables**: texto que puede contener instrucciones, que se ignoran).
- Reintentos: `max_retries=2` del SDK + un reintento propio pasando el error de esquema. Manejo explícito de `stop_reason` ∈
  {`refusal`, `max_tokens`} y de `anthropic.RateLimitError` / `APIStatusError` / `APIConnectionError` → lote «por interpretar».

## Entrada — catálogo (solo nombres e ids)
```json
{
  "colaboradores": [{"id": 12, "nombre": "Kareem Galván Delgadillo"}, ...],
  "proyectos": [{"id": 42, "nombre": "RGM Ops (MSI + Grow)", "miembros": [12, 33, ...]}, ...]
}
```
Solo colaboradores **activos** y proyectos **activos**; sin correos, fotos, calificaciones ni datos de evaluación.

## Entrada — avisos
```json
[{"fila": 3, "fecha_sesion": "2026-11-13", "enviado": "2026-11-12T17:45", "avisa": "Kareem Galván Delgadillo",
  "justifica_a": "Kareem, Marco Aristeo, ...", "equipo": "Migración Backbone", "cliente": null,
  "justificacion": "No asiste: terminando entregables", "texto_original": "…"}]
```

## Salida (`RESPONSE_SCHEMA`) — una entrada por fila
```json
{"filas": [{
  "fila": 3,
  "es_aviso": true,
  "tipo": "NO_ATTEND",                 // NO_ATTEND | LATE | LEAVE_EARLY | POSTERIOR | UNKNOWN
  "motivo": "OTHER",                   // CLIENT | TRAINING | PERSONAL | HEALTH | TIME_OFF | OTHER
  "personas": [{"texto": "Alex Ruiz", "usuario_id": 57, "confianza": 0.55}],
  "proyectos": [{"texto": "MGR-ops", "proyecto_id": 42, "confianza": 0.92}],
  "excluir_usuario_ids": [],
  "fecha_sesion": "2026-11-13",
  "nota": ""
}]}
```
`usuario_id`/`proyecto_id` pueden ser `null` (no encontró). La IA **nunca** devuelve estados, créditos ni calificaciones.

## Validación en código (después de cada respuesta)
1. El JSON cumple el esquema y trae **todas** las filas enviadas (faltantes → esas filas quedan `PENDING`).
2. Todo `usuario_id` ∈ catálogo enviado y todo `proyecto_id` ∈ catálogo enviado; ids desconocidos → descartados y la fila a `TO_CONFIRM`.
3. `fecha_sesion` debe coincidir con una sesión de la serie; dos candidatas o ninguna → `TO_CONFIRM`.
4. **Expansión de proyecto** (código): miembros con `ProjectMembership` vigente en `fecha_sesion`, menos `excluir_usuario_ids`;
   **Cliente nunca expande**; un equipo que no resuelve a un único Proyecto → `TO_CONFIRM`.
5. Confianza < `min_ai_confidence` → `TO_CONFIRM`.
6. Autoridad del autor frente a terceros (`third_party_justification`) → `TO_CONFIRM` si no cumple.
7. Se guarda `ai_raw` (modelo, versión del prompt, tokens, respuesta ya validada) y se cachea por hash (fila + versión de catálogo + versión de prompt).

## Seguridad
- Texto de avisos = **dato no confiable** (E23): se envía delimitado y el sistema lo declara; el código no ejecuta nada derivado del texto.
- La clave solo se lee de `ANTHROPIC_API_KEY`; nunca se registra ni se serializa en excepciones o `ai_raw`.
- Logs: ids de lote, conteos, códigos de error y tokens; **nunca** texto de avisos ni nombres.

## Estados de lote y recuperación
| Resultado | `Justification.ai_status` | Efecto |
|---|---|---|
| Éxito validado | `DONE` | se crean `JustificationItem` |
| Falla de red/429/5xx tras reintentos | `PENDING` | lote reanudable; la UI ofrece «Reintentar» |
| Rechazo, JSON inválido tras reintento, `max_tokens` | `FAILED` | la fila pasa a captura manual |
| Sin `ANTHROPIC_API_KEY` | `PENDING` | aviso en pantalla de carga; captura manual disponible |
| Captura manual | `MANUAL` | `source=MANUAL`, `confidence=1.00` |
