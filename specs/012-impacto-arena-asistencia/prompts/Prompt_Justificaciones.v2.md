# Prompt: Justificaciones de inasistencia (v2)

Copia todo el bloque y pégalo con el chat de Teams abierto.

Cambios respecto a la v1: dos columnas nuevas, **Enviado** (fecha y hora en que se envió el mensaje) y **Texto original** (lo que
dice el mensaje, para que la plataforma lo interprete). Todo lo demás es igual.

```
Antes de hacer cualquier cosa, pregúntame qué periodo quiero revisar y espera mi respuesta:
   a) Un rango de fechas (del DD/MM/AAAA al DD/MM/AAAA)
   b) Un mes específico (ej. noviembre 2026)
   c) Un año completo (ej. 2026)
   d) Desde una fecha hasta hoy
No sigas hasta que te confirme el periodo.

OBJETIVO
Llevar el control de asistencia de la junta o sesión a la que corresponde el CHAT ACTIVO en Teams (el que tengo abierto en pantalla). Necesito saber quién no asistirá, llegará tarde o saldrá antes, a quién cubre el aviso, por qué y CUÁNDO se envió el aviso.

LECTURA
- Trabaja solo en el chat activo. Toma su nombre exacto para el reporte.
- Haz scroll hacia arriba hasta cargar todo el periodo. Si el chat empieza después del inicio del periodo o no logras cargarlo todo, anota desde qué fecha sí leíste.
- Si hay mensajes reenviados o citados, usa SIEMPRE el autor y la fecha del mensaje ORIGINAL, no de quien reenvió.
- Solo lectura: no escribas, no reacciones y no reenvíes nada.

QUÉ CUENTA COMO JUSTIFICACIÓN
Cualquier mensaje que avise que alguien:
- NO ASISTE: "no nos vamos a poder conectar", "no podremos unirnos", "no entraremos a la sesión".
- LLEGA TARDE: "voy a llegar 15-30 min tarde", "nos unimos en cuanto acabemos", "cuando termine me uno", "los alcanzamos".
- SALE ANTES: "nos tenemos que ir temprano", "me paso a otra reunión", "me muevo de sesión".
- AVISO POSTERIOR: avisa después de la sesión que no pudo entrar.
Ignora bromas, reacciones, pruebas y anuncios generales. Si un aviso se refiere claramente a otra sesión distinta a la del chat, exclúyelo y anótalo en Notas.

A QUIÉN CUBRE EL AVISO
- Incluye al autor si se incluye ("Nat y yo", "nos", "andamos", "estamos").
- Incluye a todas las personas que nombre. Si un mensaje posterior del mismo autor lista los nombres, úsalo para completar el aviso.
- Si avisa por un equipo sin dar nombres, escribe "Equipo [nombre]".
- Escribe los nombres y el nombre del equipo o proyecto tal como aparecen, aunque tengan errores de dedo; no los corrijas ni inventes apellidos.

TABLA
Una sola tabla con UNA fila por aviso (no por persona), ordenada por fecha de la sesión y luego por hora de envío:
| Fecha | Enviado | Avisa | Justifica a | Equipo | Cliente | Justificación | Texto original |
- Fecha: DD/MM/AAAA de la sesión a la que se refiere el aviso.
- Enviado: DD/MM/AAAA HH:MM (24 h, hora de Ciudad de México) en que se ENVIÓ el mensaje original. Si el mensaje fue reenviado o citado, la del mensaje original. Si Teams solo muestra "ayer" u "hoy", conviértelo a la fecha real. Si no puedes saberlo, escribe "—".
- Avisa: nombre completo del autor original del mensaje.
- Justifica a: todas las personas cubiertas, separadas por coma.
- Equipo y Cliente: solo si se mencionan en el mensaje; si no, "—".
- Justificación: tipo (No asiste / Llega tarde / Sale antes / Aviso posterior) + ":" + motivo en 8 palabras o menos.
- Texto original: el mensaje tal como se escribió, en una sola línea (cambia los saltos de línea por " / " y no uses el carácter "|"). Máximo 300 caracteres; si es más largo, corta y termina con "…".

ENTREGA: ARCHIVO .md
Genera un archivo Markdown y entrégamelo para descargar.
- Nombre del archivo: Justificaciones_<NombreDelChat>_<AAAA-MM-DD>_a_<AAAA-MM-DD>_generado_<AAAA-MM-DD_HHMM>.md
  (usa guiones en lugar de espacios en el nombre del chat; sin acentos ni símbolos)
- Contenido del archivo, en este orden:
  # Justificaciones · <Nombre del chat>
  - **Periodo:** DD/MM/AAAA al DD/MM/AAAA
  - **Generado:** DD/MM/AAAA HH:MM (hora CDMX)
  - **Chat leído desde:** DD/MM/AAAA
  (tabla)
  ## Notas
  - Avisos excluidos por ser de otras sesiones.
  - Apodos o nombres incompletos para mapear.
Si no hay avisos, el archivo lleva el encabezado y la línea: "Sin avisos de ausencia en el periodo revisado."
En el chat, responde solo con una línea de resumen y el archivo.
```
