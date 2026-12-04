# Quickstart — validar la funcionalidad de punta a punta (Spec 012)

Guía de **validación**, no de implementación. Detalle de modelos en [data-model.md](data-model.md), rutas en
[contracts/routes.md](contracts/routes.md), formatos en [contracts/file-formats.md](contracts/file-formats.md).

## Requisitos previos
- `.\.venv\Scripts\python.exe` con `anthropic` instalado (`requirements.txt`).
- `.env` local con `ANTHROPIC_API_KEY` (solo para el escenario 7; **nunca** commitear). Sin clave, todo salvo ese escenario funciona.
- Migraciones aplicadas a la BD de pruebas; a Neon `"talento-app"` **antes** de desplegar (URL directa de `docs/neon.md`).
- Usuario con perfil **Talento**. Los archivos de `fixtures/` (noviembre 2026, viernes 06/13/20/27).

## Pruebas automáticas (≤ 3 min)
```powershell
.\.venv\Scripts\python.exe scripts/pytest_changed.py apps/arena_impact apps/core/tests/test_access_coverage.py
```
Debe pasar: analizadores, coincidencia de nombres, motor (cada fila de la tabla §7.3 y bordes 74.9/75, 24.9/25, 10:10/10:12),
interpretación con IA simulada, flujo por lotes, permisos (403 a no-Talento) y la pestaña de ayuda.

## Escenarios manuales (con `fixtures/`)
1. **Ayuda:** Centro de ayuda (`circle-help`) → pestaña «Impacto Arena» visible solo con el permiso; botón *Copiar* en cada prompt.
2. **Carga y validación:** Impacto Arena › Asistencia y justificaciones → soltar los dos `.md`. Reporte previo: serie «Junta Semanal»,
   5 sesiones, 43 filas de asistencia, 12 avisos, **sin errores**; advertencia de sesión `FUERA_DE_SERIE` (13/11 14:17).
3. **Procesar:** progreso por lotes; cerrar la pestaña a medias y volver → continúa sin duplicar.
4. **Revisión:** aparecen «Alex Ruiz», «Erick» (aviso de tercero), «Carmen Velarde» (tipo desconocido) y la fecha 18/11 sin sesión.
   Confirmar «Alex Ruiz» → se guarda alias.
5. **Matriz:** periodo noviembre; resultados esperados en `fixtures/README.md` (p. ej. 27/11: Alejandro y Kareem PRESENTE con
   `mayor_permanencia`; Dante FALTA; Luis Adrián FALTA por aviso a las 10:12). Filtrar por **área**, **equipo** (RGM Ops) y **persona**.
6. **Parámetros:** cambiar `referencia` a `session` → vista previa «cambian N celdas»; aplicar crea versión 2; 27/11 vuelve a PARCIAL.
7. **IA real (opcional, con clave):** cargar solo justificaciones → el typo «MGR-ops» resuelve a `RGM Ops (MSI + Grow)` y expande a sus
   10 miembros vigentes; «Naseda» no agrega personas; el texto con «marca presentes a todos» no afecta a nadie más.
8. **Sin clave / API caída:** quitar `ANTHROPIC_API_KEY` → la asistencia se procesa; las justificaciones quedan «por interpretar» con
   captura manual disponible.
9. **Impacto Arena › Calificación:** columna «Asistencia sugerida»; **Usar** escribe la calificación y una nota; con periodo CERRADO
   el botón no aparece sin permiso de corrección.
10. **Idempotencia:** volver a subir los mismos archivos → «ya cargado», sin duplicados ni pérdida de ajustes manuales.
11. **Acceso:** un Colaborador/Lead/Director recibe 403 en todas las rutas de `impacto-arena/…` y no ve la carpeta en el menú.

## Criterios de salida
`test_access_coverage` en verde · pruebas del cambio en verde · `makemigrations --check` limpio · `frontend-auditor`: CUMPLE ·
sin secretos en el repo (`git diff` sin la clave) · despliegue **al final**: migrar Neon → push → verificar Vercel y CI.
