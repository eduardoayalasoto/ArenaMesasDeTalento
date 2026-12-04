# Prompt: Asistencia a la junta

Solo funciona si lo corre el organizador o un coorganizador de la reunión: Teams no muestra el reporte de asistencia a nadie más. Copia todo el bloque y pégalo con el chat de la reunión abierto.

```
Antes de hacer cualquier cosa, pregúntame qué periodo quiero revisar y espera mi respuesta:
   a) Un rango de fechas (del DD/MM/AAAA al DD/MM/AAAA)
   b) Un mes específico (ej. noviembre 2026)
   c) Un año completo (ej. 2026)
   d) Desde una fecha hasta hoy
No sigas hasta que te confirme el periodo.

OBJETIVO
Obtener la asistencia de cada sesión de la reunión ligada al CHAT ACTIVO en Teams (el que tengo abierto en pantalla): quién se conectó, a qué hora entró, a qué hora salió y cuánto tiempo estuvo.

LECTURA
- Trabaja solo en el chat activo. Toma su nombre exacto para el reporte.
- Abre la pestaña "Attendance"/"Asistencia" del chat. En el selector de fechas aparecen todos los reportes; revisa TODOS los que caigan en el periodo.
- De cada reporte toma: fecha, hora de inicio y fin, y por participante: primera entrada, última salida y duración en la reunión ("In-meeting duration"). Haz scroll en la lista de participantes para no perder a nadie.
- Teams parte una misma sesión en varios reportes cuando la llamada se corta o se reinicia (ej. reportes de 1 asistente con pocos segundos). Junta los reportes del mismo día que estén a menos de 60 minutos entre sí como UNA sola sesión. Por persona: entrada = la más temprana, salida = la más tardía, tiempo = suma de duraciones, conexiones = número de reportes en los que aparece. Si hay más de 60 minutos de separación, trátalos como sesiones distintas (mañana / tarde).
- Lee los datos en pantalla. NO descargues archivos sin preguntarme.
- Si no tienes acceso al reporte, dímelo y detente.
- Solo lectura: no escribas, no reacciones y no cambies nada.

ZONA HORARIA
- Todas las horas van en hora de Ciudad de México (America/Mexico_City), formato 24 h HH:MM.
- Revisa en qué zona horaria muestra Teams las horas (la del navegador). Si ya es CDMX, no conviertas; si no, convierte. Anota la zona original en el reporte.

TABLA
Una sola tabla para todo el periodo, ordenada por fecha y luego por hora de entrada:
| Fecha | Sesión | Duración sesión | Persona | Entrada | Salida | Tiempo en junta | % de la junta | Conexiones | Observación |
- Fecha: DD/MM/AAAA.
- Sesión: HH:MM–HH:MM (inicio del primer reporte y fin del último de esa sesión).
- Duración sesión: H:MM.
- Persona: nombre completo tal como aparece en el reporte.
- Entrada / Salida: HH:MM (CDMX).
- Tiempo en junta: suma real de tiempo conectado, H:MM.
- % de la junta: Tiempo en junta ÷ Duración sesión, sin decimales, máximo 100%.
- Conexiones: número de veces que se conectó.
- Observación: "Tarde" si entró más de 15 min después del inicio; "<50%" si estuvo menos de la mitad; ambas si aplica; "—" si ninguna.
Excluye bots, salas y cuentas de grabación o transcripción. Marca invitados externos con "(externo)".

ENTREGA: ARCHIVO .md
Genera un archivo Markdown y entrégamelo para descargar.
- Nombre del archivo: Asistencia_<NombreDelChat>_<AAAA-MM-DD>_a_<AAAA-MM-DD>_generado_<AAAA-MM-DD_HHMM>.md
  (usa guiones en lugar de espacios en el nombre del chat; sin acentos ni símbolos)
- Contenido del archivo, en este orden:
  # Asistencia · <Nombre del chat>
  - **Periodo:** DD/MM/AAAA al DD/MM/AAAA
  - **Generado:** DD/MM/AAAA HH:MM (hora CDMX)
  - **Zona horaria original:** <zona>
  - **Sesiones:** N
  (tabla)
  ## Notas
  - Sesiones que se armaron juntando varios reportes.
  - Sesiones atípicas (muy cortas o con pocos asistentes).
Si no hay sesiones, el archivo lleva el encabezado y la línea: "Sin sesiones con reporte de asistencia en el periodo revisado."
En el chat, responde solo con una línea de resumen y el archivo.
```
