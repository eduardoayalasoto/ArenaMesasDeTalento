# Contrato — Formato de los archivos `.md`

Fuente de verdad de ejemplo: `fixtures/` y `prompts/`. El analizador identifica columnas **por nombre** (no por posición) y es
estricto con lo obligatorio.

## Común
- Codificación UTF-8; saltos de línea LF o CRLF.
- Encabezado 1: `# Asistencia · <chat>` o `# Justificaciones · <chat>` (separador « · »). Determina el `kind`.
- Metadatos en viñetas: `- **Periodo:** DD/MM/AAAA al DD/MM/AAAA`, `- **Generado:** DD/MM/AAAA HH:MM (hora CDMX)`.
- Una tabla Markdown (fila de encabezado + separador `|---|`), luego `## Notas` opcional (se conserva como texto).
- Valor vacío = `—`. Fechas `DD/MM/AAAA`; horas `HH:MM` 24 h; duraciones `H:MM`; porcentajes `NN%`.
- Cuerpo vacío válido: la línea exacta «Sin sesiones con reporte de asistencia en el periodo revisado.» /
  «Sin avisos de ausencia en el periodo revisado.» → 0 filas, sin error.

## Asistencia
Metadatos: `Zona horaria original`, `Sesiones: N`.
Columnas **obligatorias**: `Fecha`, `Sesión` (`HH:MM–HH:MM`, guion largo o corto), `Duración sesión`, `Persona`, `Entrada`, `Salida`,
`Tiempo en junta`, `Conexiones`. **Opcionales/ignoradas**: `% de la junta`, `Observación`.
Validaciones (error → rechazo del archivo con línea): fecha/hora/duración con formato inválido; `Salida` < `Entrada`;
`Tiempo en junta` > `Duración sesión` + 1 min; `Persona` vacía; metadato `Sesiones: N` ≠ n.º de sesiones distintas (**advertencia**, E3);
la misma (sesión, persona) dos veces (advertencia: se suman acotando a la duración).
Sufijo `(externo)` en `Persona` → externo.

## Justificaciones
Metadatos: `Chat leído desde`.
Columnas **obligatorias**: `Fecha`, `Avisa`, `Justifica a`, `Justificación` (`<tipo>: <motivo>`).
**Opcionales**: `Enviado` (`DD/MM/AAAA HH:MM`; `—` = desconocido), `Equipo`, `Cliente`, `Texto original`.
Tipos reconocidos (prefijo antes de «:»): `No asiste`, `Llega tarde`, `Sale antes`, `Aviso posterior`; otro prefijo → la fila entra como
**por confirmar** (no es error del archivo).
Validaciones: `Fecha` inválida → error de línea; `Enviado` posterior a `Generado` → advertencia; `Chat leído desde` posterior al
inicio del periodo → advertencia de archivo incompleto (E3).
Cada fila del archivo = **un aviso** (`Justification`); la plataforma lo descompone en un `JustificationItem` por persona y sesión.

## Identidad del archivo
`sha256` del contenido normalizado (LF, sin espacios finales). Misma huella + misma serie = «ya cargado»; se informa y no se duplica.
Archivos nuevos que se traslapan en fechas se **unen** por (sesión, persona) y por `row_hash` (E2, E29).
