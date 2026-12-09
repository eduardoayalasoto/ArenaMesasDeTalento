---
name: arena-crud-screen
description: Receta obligatoria para construir o modificar cualquier pantalla de índice/CRUD, formulario, drawer o filtro de arena-talento (Mesa de Talento). Úsala SIEMPRE antes de escribir plantillas de lista, crear/editar, drawers o filtros.
---

# Pantalla CRUD de arena-talento (receta única)

Fuente de verdad: `DESIGN_SYSTEM.md` §6 y `CLAUDE.md`. Esta skill es el orden de trabajo; si algo no está aquí, se busca ahí.

## 1. Anatomía de un índice (en este orden, siempre)
1. **Encabezado**: título `text-xl font-semibold` + descripción de una frase en `text-base-content/75` (más chica) a la izquierda;
   a la derecha **`_create_button.html`** («+ Nuevo/Nueva …»). *Todo CRUD tiene botón de crear*; si la regla de negocio lo impide
   (p. ej. un esquema por periodo ya creado), el botón se muestra **deshabilitado con tooltip que explica por qué**, nunca desaparece.
2. **Filtros**: `{% filter_bar %}` + `_search_input` + `_select_filter` (htmx GET en vivo, sin «Filtrar», sin POST).
3. **Tabla** (`.table`, contenedor `rounded-2xl border`): jamás scroll en X; solo columnas que discriminan (sin conteos triviales,
   sin «Nota», sin «Actualizado» salvo que se pida); datos de estado/valor como **pills** (`badge badge-soft`); datos cortos con
   `whitespace-nowrap`; última columna **Acciones** con `_row_action.html` (solo ícono): «Ver y editar», activar/desactivar,
   eliminar con `_confirm.html` (solo si la regla lo permite).
4. **Paginación** `_pagination.html` (htmx GET) si hay más de una página.

## 2. Crear y editar = drawer
`_drawer.html` de **1/3** de pantalla (`size="half"` = 1/2 solo para tablas/matrices; nunca más). Mismo drawer para alta y edición.
Contenido en **una columna**; campos con `{% form_fields form %}` en cuadrícula (en página completa: 3 columnas, campo = 1 col,
texto largo = 2, nunca ancho completo). Botones al final: un primario «Guardar» + «Cancelar» ghost.

## 3. Campos
- Asterisco **solo** en obligatorios, pegado a la etiqueta. **Nunca** el texto «(opcional)».
- Cada campo: `help_text` en el Form → ícono «i» con tooltip (`_field_help.html`).
- Validación en pantalla antes del POST: `data-validate novalidate` en el `<form>`; el servidor revalida.
- Un campo suelto editado en línea se guarda solo (htmx `hx-trigger="change"` + toast); jamás un «Guardar» para un solo campo.

## 4. Backend
`@login_required` + `@requires("clave")` (registry + seed + legacy + `test_access_coverage`), lógica en `apps/core/services/`,
Django Forms, `transaction.atomic` si escribe en 2+ modelos, `select_related/prefetch_related`, bitácora en cambios de catálogo.

## 5. Antes de decir «listo»
- Tipografía: texto regular = `text-base` (13 px); sin tamaños inventados. Texto en español (México).
- `static/css/app.css` recompilado (`tailwindcss.exe`).
- Prueba del cambio (`test_list_standard.py` ya audita: botón de crear en cada CRUD, drawers 1/3, sin `col-span-full`, sin «(opcional)»).
- Medir a 1280 y 768 px: sin scroll en X, controles alineados.
