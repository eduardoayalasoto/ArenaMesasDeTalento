# Quickstart de validación — Spec 013

Prerrequisitos: BD de pruebas Neon (`--reuse-db`), usuarios de prueba con `password=None`, perfil Talento; periodo abierto con las reuniones sembradas por la migración `0006`.

## Q1. Catálogo
1. Abrir «Reuniones y eventos»: aparecen Junta Semanal, Be Arena Online y Junta de Ciencia de Datos.
2. Crear una reunión evento con fecha y permanencia 20 %; editarla; desactivarla. **Esperado**: no se puede quitar si tiene historial; toast en cada acción.

## Q2. Esquema 100 %
1. Esquema del semestre: Analítica 50/0/50, Consultoría 100/0/0, Dirección 100/0/0, Corporativo 100/0/0, Desarrollo 100/0/0 (Junta Semanal / Be Arena / CD).
2. Cambiar Analítica a 50/0/40 y guardar. **Esperado**: error en la fila, suma visible, no guarda (también con el HTML manipulado: el servidor rechaza).
3. Crear un departamento nuevo: aparece como fila en 0 % y bloquea guardar.

## Q3. Carga por reunión
1. Subir `asistencia_cd.md` (Clave `junta-cd`) eligiendo Junta Semanal. **Esperado**: error con ambos nombres, sin escrituras.
2. Subir el mismo archivo eligiendo Junta de Ciencia de Datos: se procesa. Subirlo otra vez: «Ya cargado».
3. **Be Arena Online (archivos inventados)**: `asistencia_be_arena.md` con la misma tabla que la de la Junta Semanal, encabezado `Reunión: Be Arena Online` / `Clave: be-arena-online`. **Esperado**: sesiones en esa reunión, asistentes asignados, 0 % en el esquema = sin efecto en calificación.

## Q4. Cálculo
1. Persona de Consultoría con 2 faltas en la Junta Semanal y asistencia a una CD: **Esperado**: calificación = banda de 2 faltas (2.00); la CD no genera faltas.
2. Persona de Analítica 0 faltas JS y 1 falta CD: (4 + 3) / 2 = 3.50.
3. Persona que ingresa el 10/nov: sesiones previas ignoradas. Persona de baja: estado «Revisar».
4. Reunión con ponderación pero sin sesiones: se excluye y las demás ponderaciones suman 100 %.

## Q5. Ajuste y publicación
1. Ajustar −0.5 con motivo: final 3.00, bitácora con autor y motivo. Sin motivo: rechazo. Fuera de tope: rechazo.
2. Publicar: vista previa calculada vs publicada; confirmar. Repetir: idempotente (sin duplicar líneas en `notes`).
3. Persona sin perfil Talento: 403 en ajuste y publicación.

## Q6. Migración
Simulación: conteos antes/después de periodos, sesiones, outcomes, `ArenaImpactScore` y `FinalScore` iguales; la calificación de Junta Semanal de periodos cerrados no cambia (`LEGACY`).

## Q7. Control de cálculo (auditoría)
1. Periodo nuevo sin esquema (o recién abierto): clonado del anterior; si falta, todas «Revisar: sin esquema» y ningún `SessionOutcome` se borra.
2. Carga tardía o override de celda en periodo `FROZEN`: sin cambios en `MeetingScore`/`ImpactResult`.
3. Evento Be Arena Online con una sesión: 0 faltas = 4; ausente = 1; todo justificado con tratamiento neutral = «Sin datos».
4. Dos reuniones el mismo día con el mismo aviso: ambos se registran. Time Off cubre sesiones de las dos reuniones.
5. Persona sin posición: «Revisar: sin área». Persona que cambió de área: marcada.
6. Desactivar una reunión con ponderación > 0: bloqueado con las áreas a reajustar. Fila con 33.33 + 33.33 + 33.33: el servidor rechaza y muestra el residuo 0.01.
7. Ajuste acumulado que supera el tope o saca de 1–4: rechazado; `FIXED` sobre persona sin calculada: aceptado con motivo y «Revisar»; ajuste inverso (`reverts`) deshace sin editar historial.
8. Publicar dos veces: sin duplicar la línea `[IA-auto]`, texto libre de `notes` intacto; si una persona falla, las demás se publican y se reporta.
9. Pantalla de captura manual de Evaluaciones: solo lectura para publicadas aquí; `use_suggestion` redirige.
10. Listado maestro: `assertNumQueries` constante con 90 personas; `recompute` con 6 reuniones < 30 s.

## Q8. Pruebas de interfaz
- `test_scheme.py` renderiza la matriz con `aria-label` por celda, columna sticky, fila de suma y `disabled` en periodo cerrado; el POST con payload manipulado se rechaza.
- Sin `?reunion=` el botón de subir está deshabilitado y el POST se rechaza; sin `fetch(` ni `style=` en `templates/arena_impact/`.
- Botones de fila sin texto; «Nueva reunión» con `plus`.
- Menú: `also_active`, breadcrumb y permisos 403 (`test_access_coverage`, `test_shared_components`).
- Revisión manual en Chrome a 1440 px y 390 px, temas `arena` y `business`.

## Controles de calidad antes del commit
- `test_scheme.py` y los archivos tocados en verde (≤ 3 min); `test_access_coverage` y `test_shared_components` en verde.
- Prueba de número de consultas del listado maestro (sin N+1).
- `frontend-auditor` → CUMPLE; CSS recompilado.
- `stop_checks.py`: sin `models.py` sin migración.
