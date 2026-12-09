# Contrato del encabezado de archivos y prompts por reunión

Aplica igual a **todas** las reuniones (Junta Semanal, Be Arena Online, Junta de Ciencia de Datos y las futuras).

## Archivos `.md` (salida de los prompts)

Encabezado actual (spec 012) más dos bullets nuevos:

```
# Asistencia · <nombre del chat>

- **Reunión:** <nombre de la reunión>
- **Clave:** <slug de la reunión>
- **Periodo:** 01/11/2026 al 30/11/2026
- **Generado:** 2026-12-03 14:00
- **Sesiones:** 4
```

El de justificaciones lleva el mismo `Reunión` y `Clave` y `# Justificaciones · <chat>`.

### Validación al subir
| Caso | Resultado |
|---|---|
| `Clave` = reunión elegida | Se procesa |
| `Clave` ≠ reunión elegida | **Error**: «Este archivo es de la reunión X; elegiste Y». No se guarda nada |
| Sin `Clave` (archivos de la spec 012) | **Aviso** y se asigna a la reunión elegida |
| Chat del encabezado distinto al configurado de la reunión | Aviso (no bloquea) |
| Mezcla de reuniones dentro de un mismo lote de varios archivos | Cada archivo se valida contra la reunión elegida; el que no coincide se rechaza solo |

## Prompts por reunión
- Se generan desde plantillas con `{{reunion}}`, `{{clave}}` y `{{chat}}` y se muestran en la pantalla de carga al elegir la reunión (componente `_prompt_box`, copiables/descargables).
- Cada prompt termina con: «Ejecuta este prompt **solo en el chat «{{chat}}»**; quien lo ejecuta es responsable de que sea el chat correcto».
- El prompt de asistencia pide la salida con el mismo formato de tabla de hoy (Teams); no cambia para eventos como Be Arena Online.
- Las plantillas viven en `apps/arena_impact/prompts/` (`attendance_v2.md`, `justifications_v2.md`) y se comparan en una prueba contra las constantes que ve el usuario.

## Archivo de prueba de Be Arena Online (inventado)
Misma tabla que la asistencia de la Junta Semanal; solo cambian `Reunión: Be Arena Online`, `Clave: be-arena-online` y el chat. Se usa en la prueba de aceptación de la historia 2.
