# Contrato de rutas — Spec 013

Montadas en `impacto-arena/` (app `arena_impact`). Todas: `@login_required` + `@requires(<clave>)`, solo Talento; todas las escrituras son `POST` con formulario Django, CSRF y respuesta htmx (parcial HTML + toast). Las claves están en `apps/access/registry.py` con estas rutas.

| Ruta (nombre) | Método | Clave | Qué hace | Respuesta |
|---|---|---|---|---|
| `reuniones/` (`meetings`) | GET | `arena_meetings.manage` | Catálogo de reuniones y eventos (tabla, búsqueda htmx) | página / parcial de filas |
| `reuniones/nueva/` (`meeting_new`) | GET/POST | `arena_meetings.manage` | Drawer de alta | drawer / fila + toast |
| `reuniones/<id>/` (`meeting_edit`) | GET/POST | `arena_meetings.manage` | Drawer ver/editar; si cambia horario o fechas con sesiones cargadas, paso de confirmación con conteos y reclasificación | drawer / fila + toast |
| `reuniones/<id>/estado/` (`meeting_toggle`) | POST | `arena_meetings.manage` | Activar/desactivar (`_confirm`) | fila + toast |
| `reuniones/<id>/prompts/` (`meeting_prompts`) | GET | `arena_attendance.manage` | Prompts de asistencia y justificaciones de esa reunión | parcial `_prompts_box` |
| `esquema/` (`scheme`) | GET | `arena_scheme.manage` | Matriz de ponderación del periodo (`?periodo=`) | página |
| `esquema/guardar/` (`scheme_save`) | POST | `arena_scheme.manage` | Valida 100 % por área y guarda; pide confirmación si hay datos | parcial + toast / errores por fila |
| `esquema/vista-previa/` (`scheme_preview`) | POST | `arena_scheme.manage` | Calificación de personas ejemplo con las ponderaciones propuestas (no guarda) | parcial `_scheme_preview` |
| `esquema/copiar/` (`scheme_copy`) | POST | `arena_scheme.manage` | Copia el esquema del periodo anterior | página + toast |
| `calificaciones/` (`scores`) | GET | `arena_scores.view` | Listado maestro (`?periodo=&area=&estado=`), exportar CSV | página / parcial tabla |
| `calificaciones/exportar.csv` (`scores_export`) | GET | `arena_scores.view` | CSV del listado filtrado | archivo |
| `calificaciones/<user_id>/` (`score_detail`) | GET | `arena_scores.view` | Drawer con desglose por reunión (faltas, sesiones, banda), ajustes e historial | drawer |
| `calificaciones/<user_id>/revisado/` (`score_reviewed`) | POST | `arena_scores.adjust` | Marca «Revisar» como revisado (autor y fecha) | fila + toast |
| `calificaciones/<user_id>/ajuste/` (`score_adjust`) | GET/POST | `arena_scores.adjust` | Modal de ajuste (delta o valor fijo + motivo; vista previa del resultado por htmx) | modal / fila + toast |
| `calificaciones/publicar/` (`scores_publish`) | GET/POST | `arena_scores.adjust` | Vista previa calculada vs publicada y confirmación | modal / toast |
| `asistencia/?reunion=<id>` (`upload`, existente) | GET | `arena_attendance.manage` | Selector de reunión obligatorio; sin reunión, subida deshabilitada y el POST se rechaza en servidor | página |
| `sugerencia/<user_id>/<period_id>/usar/` (`use_suggestion`, spec 012) | POST | — | **Retirada**: redirige al listado de calificaciones | redirección |
| `matriz/?reunion=<id>` (`matrix`, existente) | GET | `arena_attendance.view` | Matriz por reunión | página |

## Reglas de respuesta
- Errores de validación: HTTP 200 con el parcial y errores por campo (htmx), o 422 + `HX-Reswap: none` + toast de error cuando no hay parcial que pintar.
- Toda acción de lista lleva `hx-indicator` y `hx-disabled-elt`; no se hace `fetch` desde Alpine.
- Parámetros de URL solo con ids y filtros públicos; ningún dato personal.
- Periodo cerrado: las rutas de ajuste y publicación responden 403 con mensaje salvo `period.closed.correct` + motivo; el **esquema** de un periodo cerrado nunca se edita.

## Navegación (menú como datos)
- «Modelo de evaluación» › «Esquema de Impacto Arena» → `arena_impact:scheme`
- «Modelo de evaluación» › «Reuniones y eventos» → `arena_impact:meetings`
- «Mesa de Talento» › grupo «Asistencia» (renombrado desde «Impacto Arena» para no repetir el nombre) › «Calificaciones de Impacto Arena» (primero) → `arena_impact:scores`; se conservan «Matriz de asistencia» y «Cargar asistencia».
