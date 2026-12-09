# DESIGN_SYSTEM.md — arena-talento

**Ley para todo cambio visual.** arena-talento comparte el sistema de diseño de **arena-crm**
(`../arena-crm/DESIGN_SYSTEM.md`, daisyUI 5 desde 2026-09-22): mismo stack, tema, tipografía,
componentes y reglas. **Decisión (2026-10-08, reafirmada 2026-10-28): ambos sistemas se ven
EXACTAMENTE igual.** Shell, navbar, login, tema (paleta oficial de Arena), escala tipográfica, modo
oscuro, vendors y componentes son los mismos; las únicas diferencias son el acento de la marca
(«talento» naranja / «crm» teal), el contenido del menú y la URL de inicio. **Archivos idénticos en
ambos repos** (cambiar uno = cambiar el otro): `components/_nav_menu.html` y
`components/_breadcrumb.html` (este último solo difiere en la URL de inicio). Este
archivo fija solo eso; donde no diga nada, aplica el documento de arena-crm. Plan y estado de la migración:
`docs/PLAN_MIGRACION_DISENO.md`.

## 1. Stack (sin CDN, sin Node)
Tailwind v4 (`tailwindcss.exe` standalone, `.\build_css.ps1`) + **daisyUI 5.7.43** vendorizado
(`static/vendor/daisyui/5.7.43/*.mjs`, `@plugin` con ruta relativa) + htmx + Alpine (solo estado
local de UI) + Lucide. Entrada: `static/src/input.css`; salida versionada: `static/css/app.css`.

## 2. Tema y color
- Tema **`arena`**: `data-theme="arena"` en `<html>`. **Colores = paleta oficial de Arena**
  (`../arena-os/DESIGN_KIT.md` §1, desde 2026-10-28; el verde menta anterior daba ~2:1 de
  contraste). Mismos valores en arena-crm:

  | Token | Claro (`arena`) | Uso |
  |---|---|---|
  | `primary` | morado `#804971` (texto blanco, 6.75:1) | botones, ligas, foco de campos, ítem activo del menú, paneles informativos |
  | `secondary` | navy `#3A4263` (texto blanco) | nivel actual del breadcrumb, selección en selectores, avatar |
  | `accent` | teal `#6AB6A1` | acentos puntuales |
  | `neutral` | navy `#242D51` | navbar y menú desplegable |
  | `success` / `info` / `warning` / `error` | `#08875D` / `#3274A3` / `#F3B843` / `#E02D3C` | estados (siempre con ícono o texto) |

  Oscuro (`business`): `primary` `#D984CE` con texto `#1D2433`. **Nunca** usar `text-secondary` /
  `text-primary` sobre `bg-neutral` (navy sobre navy): sobre el navbar los textos van en
  `text-neutral-content(/70–/85)` y el activo como píldora `bg-primary text-primary-content`.
  Atenuados mínimos para AA: `text-base-content/75` sobre blanco, `text-neutral-content/70` sobre navy.
- **Solo tokens semánticos** en código nuevo: `bg-base-100/200/300`, `text-base-content(/60)`,
  `bg-neutral`/`text-neutral-content` (navy `#242D51`), `btn-primary`, `badge-success`, etc.
  Prohibidos hex sueltos y la paleta cruda de Tailwind (`slate-*`, `gray-*`, `emerald-*`…): el
  navy legado `arena-*` ya no existe (se migró a `primary` el 2026-10-08).
- **Acento de producto: naranja «talento»** — `talento-300 #FFB45A` → `talento-600 #F2711C`
  (degradado). **Solo en la marca** (en arena-crm el acento de marca es el teal de «crm»; es lo
único verde de ese sistema). Contadores = `badge-error`.
- Modo oscuro (`business`) disponible con el mismo toggle del menú de usuario que el CRM
  (`static/js/theme_toggle.js`, clave `arena_talento_theme`). **Por defecto SIEMPRE claro**
  (2026-10-08): no se hereda la preferencia del sistema operativo; el oscuro solo si la persona
  lo activa. Igual en arena-crm.

## 3. Tipografía
Una sola familia: **Quicksand** self-hosted (`static/fonts/`) y **la misma escala del CRM**
(desde 2026-12-08, −1 punto: `text-sm` = 10 px, `text-base` = 13 px, `text-lg` = 15 px, `text-xl` = 17 px…), en `static/src/input.css`.
El texto regular es `text-base`; no se sube por pantalla.

## 4. Marca
Lockup **«arenatalento»**: `{% include "components/_brand_mark.html" %}` — ícono de Arena +
«arena» (`primary-100`) + «talento» en degradado naranja, Quicksand 700. Sobre fondo oscuro
(navbar, panel de login). Nunca recrear el logo a mano.

## 5. Navegación
**Navbar superior** (`templates/_navbar.html`), sin sidebar; contenedor `max-w-6xl`.

### 5.1 Menú — componente `components/_nav_menu.html` (idéntico en arena-crm)
- Hamburguesa → `dropdown` (`bg-neutral`, `w-72`) → `{% include "components/_nav_menu.html" with
  on_navigate="menuOpen = false" menu_class="p-0" %}`.
- **Seis categorías (2026-11-25)**: Inicio · Arena Learn · Mesa de Talento · **Organización** (Áreas, Posiciones,
  Niveles, Posición × nivel, Ponderación de pilares) · **Modelo de evaluación** (Cuestionarios, Categorías,
  Escenarios, Periodos) · **Administración** (Usuarios, Perfiles y permisos, Proyectos). Una pantalla de
  catálogo nueva va en la categoría que corresponda a lo que define (estructura / evaluación / personas y acceso),
  no en una sola categoría gigante.
- daisyUI `menu` multinivel: **Categoría** (`<details>`, ícono Lucide) › **grupo** opcional
  (`menu-title`, p. ej. Mi evaluación · Por validar · Comité en Mesa de Talento) › **ítem** (ícono
  Lucide). La categoría `inicio` se pinta como accesos directos, sin desplegable.
- **Al abrir, la categoría de la pantalla actual ya está desplegada** (`nav_active_category`) y el
  ítem actual es la píldora morada `menu-active bg-primary text-primary-content` con
  `aria-current="page"`; la categoría activa lleva un punto morado (+ texto `sr-only`).
  Acordeón: una categoría abierta a la vez (Alpine, estado local).
- **El menú es datos**: `apps/core/navigation.py` (`NavCategory` / `NavItem` con `icon`, `group`,
  permiso de la matriz de la spec 005, regla de relación opcional y `also_active` = subpantallas
  que marcan ese ítem). Agregar una pantalla al menú = agregar un `NavItem`; una subpantalla
  nueva = agregar su ruta a `also_active`. **Nunca** condiciones de menú en plantillas.

### 5.2 Breadcrumb — componente `components/_breadcrumb.html` (mismo archivo que arena-crm)
- **En TODAS las pantallas, automático**: `templates/base.html` lo pinta con `nav_breadcrumb`, que
  `build_nav` deriva del mismo registro del menú:
  - pantalla del menú → Inicio › Categoría › **Ítem**
  - subpantalla (`also_active`) → Inicio › Categoría › Ítem (liga) › **título de la página**
    (`page_title`, sin sufijos « · Arena Learn» / prefijo «Mesa de Talento · »)
  - pantalla fuera del menú → Inicio › **título de la página**
  - no repite la categoría en «Inicio» ni cuando se llama igual que su ítem.
- Personalizar: la vista pasa `breadcrumb_trail` (lista de `{"label","url","icon"}`) y/o
  `breadcrumb_current`, o la plantilla redefine `{% block breadcrumb %}`.
- Estilo discreto: `text-sm`, `text-base-content/75`, íconos Lucide `w-3.5`, casa (`house`) como
  inicio, niveles sin liga (categorías) como texto, actual en `text-secondary` con `aria-current`.
- **Prohibido** escribir migas a mano o enlaces «← Volver» que repitan la miga. Solo se conserva un
  «Volver» cuando regresa a un estado que la miga no tiene (p. ej. `?periodo=` o la lista de origen
  de una evaluación a la que se llega desde varias pantallas).
- Sin buscador Ctrl+K ni contadores en el menú (el CRM no los tiene). Campana de pendientes con
  `indicator` y menú de usuario (modo oscuro · Mi perfil · Centro de ayuda · Cerrar sesión por
  POST). Diferencias inevitables: avatar con la foto real (`{% nice_avatar %}`) y Cerrar sesión
  por POST.
- **Pantallas de acceso** (login, restablecer y cambiar contraseña): pantalla partida del login del
  CRM en `accounts/_auth_card.html`; cada pantalla solo llena `{% block card %}`.

## 6. Componentes
Biblioteca en `templates/components/` con API `{% include … with … %}` (portada del CRM en la
fase 2: `_button`, `_icon_button`, `_form_field`, `_modal`, `_confirm`, `_table`, `_badge`,
`_breadcrumb`, `_empty_state`, `_toast_container`, `_spinner`, `_avatar`, más `_tabs`, `_stat`,
`_page_header`, `_filters`, `_star_rating`). Antes de escribir markup, busca el componente.

**Barras de filtros y encabezados con controles (regla dura, 2026-12-08)**: los `select`/`input` de una
barra de filtros o encabezado **nunca** van en `flex-wrap` con `min-w-*`/`flex-1` (se encimaban y cortaban
el texto con la flecha). Usa una **cuadrícula** (`grid gap-3 sm:grid-cols-2 lg:grid-cols-4`, con
`[&_select]:w-full [&_input]:w-full`) y que **cada control llene el ancho de su celda**. Distribuye de forma
balanceada: las filas deben quedar completas (la suma de `col-span` es múltiplo de las columnas; nada de
una última fila con un solo campo suelto) y el control de texto largo (p. ej. nombre de reunión) toma
`col-span-2`. Un `select` debe mostrar completo su valor más largo: si no cabe, amplía su celda. Antes de
dar por buena una pantalla con filtros, mídela en el navegador a 1280 y a 768 px de ancho y confirma que
ningún texto queda cortado por la flecha ni los controles se traslapan.

### Estándar de listas, filtros y campos (regla dura, 2026-12-08)
Antes de escribir CUALQUIER lista, filtro o campo, usa estos componentes; inventar markup propio = NO CUMPLE.

| Necesidad | Componente (único permitido) |
|---|---|
| Barra de filtros de una lista | `{% filter_bar url=… target="#id" %}…{% endfilter_bar %}` (`{% load filter_tags %}`): cuadrícula 4 col (3 con `cols=3`), controles a ancho completo de su celda, filtrado EN VIVO por htmx GET (`hx-get` + `hx-select` + `hx-push-url`), **sin botón «Filtrar»** y sin POST. «Limpiar filtros» solo si hay filtros activos (`clear_url`). |
| Buscar personas, cursos o cualquier texto | `components/_search_input.html` (daisyUI `label.input` con la lupa DENTRO de la caja). Nunca `relative` + `pl-9` ni `absolute` a mano: el texto debe empezar en el mismo punto que en los `select` vecinos. Placeholder «Buscar persona…» / «Buscar curso…». |
| Filtrar por área, estado, año, tipo, persona | `components/_select_filter.html` (`name`, `all_label` «Todas las áreas», `options` como (valor, texto), `selected`). Sin viñetas, sin padding extra, `w-full` en su celda; nunca `w-auto` ni `w-full w-auto`. |
| Lista de personas / registros | **Tabla** (`table`, encabezado `bg-base-200/50`, filas `hover`), columna «Persona» con foto (`img` 36 px redonda o `_avatar.html`) + nombre, columna final «Acciones» con `_row_action.html` (solo ícono con tooltip). **Prohibido** tarjetas/cards para listar personas o registros; las cards son solo para catálogos de contenido (cursos) y KPIs. |
| Paginación | `components/_pagination.html`: htmx GET (`hx-get` + `hx-select` + `hx-push-url`), sin POST ni recarga completa; muestra «Página X de Y · N en total». |
| Acciones de página (exportar, historial, ajustes) | Botones `btn-sm` alineados a la derecha sobre la barra de filtros: máximo 1 primario por pantalla (`_create_button.html` para «+ Nuevo …»), el resto `btn-ghost`/`btn-outline`. Nunca mezclar tamaños ni dejar botones sueltos a la izquierda. |
| Alternar vistas (Solicitudes / Planes) | `tabs` (`tabs-box` solo si son 2-3 y de nivel inferior) alineados con el contenido, nunca flotando solos. |

Reglas generales de campo: todo `select`/`input` de filtro ocupa el ancho de su celda; el texto del control empieza igual en todos;
las etiquetas visibles solo en formularios (`_form_field.html`), en filtros se usa `aria-label`; sin íconos decorativos
dentro de `select`. Las pantallas nuevas con filtros se verifican a 1280 y 768 px (ningún texto cortado ni controles
traslapados, todos los controles con el mismo alto y alineados a la misma cuadrícula).

### Estándar de drawers (regla dura, 2026-12-08)
- Todo drawer usa `components/_drawer.html` y mide **1/3 de la pantalla** (mínimo 26 rem; ancho completo en móvil). No se pasa
  `width_class`; prohibido `w-3/4`, `w-2/3`, `max-w-xl` o anchos a mano. Única excepción: la matriz de ponderación del esquema
  (`size="half"`, 1/2) porque es una tabla de columnas.
- Contenido del drawer: **UNA columna**, campos a ancho completo (`w-full`), etiqueta arriba, ayuda de una línea debajo.
  Nada de `grid-cols-2/3` para campos ni de paneles laterales: lo secundario (historial, desglose) va **debajo** en la misma columna.
- Orden: encabezado con título (lo pone el componente) → campos → bloque secundario → botones al final (`Guardar` primario,
  `Cancelar` ghost). Un solo botón primario. Alta y edición abren el mismo drawer.
- Filtros de índice: siempre `{% filter_bar %}` o su equivalente en cuadrícula con `_search_input` y `select w-full`; prohibido
  `flex-wrap` con `sm:w-NN`, `w-auto` o `relative` + `pl-9`.

### Formularios: obligatorios y validación antes del POST (regla dura, 2026-12-08)
- El asterisco de obligatorio va **pegado al texto** de la etiqueta (`fieldset-legend` ya no separa los hijos); nunca flotando a la derecha.
- Todo formulario con campos obligatorios lleva `data-validate novalidate`: `static/js/form_validate.js` revisa en pantalla ANTES de
  enviar, no hace el POST si falta algo, marca el error debajo de cada campo (o del grupo de radios) y enfoca el primero.
  El servidor revalida siempre y, si devuelve errores, la vista se desplaza al primero.

### Edición en línea = guardado automático con htmx (regla dura, 2026-12-08)
- Un campo que se edita «a media pantalla» (nota, nivel, costo, nombre de una etiqueta, estado) **se guarda solo** con htmx al
  cambiar: `hx-post` + `hx-trigger="change"` + `hx-sync="this:replace"` + `hx-indicator` + toast de resultado (`HX-Trigger: toast`).
  **Prohibido** un botón «Guardar» suelto junto a un solo campo. Si el servidor rechaza, se muestra el error junto al campo.
- Los botones Guardar/Enviar quedan para formularios completos (drawer, alta, reseña), siempre al final y con validación en pantalla.
- Las evidencias se muestran con vista previa real (imagen o PDF enmarcado) y enlace a abrir en otra pestaña
  (`learning/_evidence_preview.html`).

### Campos y formularios de crear/editar (regla dura, 2026-12-08)
- **Un campo nunca ocupa el ancho completo de la pantalla.** Cuadrícula de 3 columnas en escritorio (2 en tablet, 1 en móvil): un
  campo = 1 columna; textos largos (nombre, liga, áreas de texto, etiquetas) = **máximo 2 columnas**. Prohibido `col-span-full`,
  `col-span-3` y `w-full` sobre una fila completa. Agrupa por afinidad (identidad → clasificación → cifras → fechas → texto largo).
- **Todo campo lleva su «i» con tooltip** (`components/_field_help.html`): se alimenta del `help_text` del campo en el Form; cada campo
  de un formulario de crear/editar debe tener `help_text` (qué es, formato, para qué sirve). El asterisco de obligatorio va pegado al texto.
- Se renderiza SOLO con `{% load form_tags %}` + `{% form_fields form [order=] [wide=] [only=] [exclude=] %}`
  (`components/_form_fields.html`); para un campo suelto, `components/_form_field.html`. No se arma markup de campo a mano.

### Tablas e índices (regla dura, 2026-12-08)
- **Un índice nunca tiene scroll horizontal.** Las celdas y encabezados parten por palabras (regla global en `.table`); si hace falta
  más espacio, se apilan dos datos en una misma celda en dos renglones, **nunca se parte una frase ni un dato corto** (periodos como
  `2026-S2`, fechas, estados, nombres de clave llevan `whitespace-nowrap`).
- Solo columnas que discriminan: **no** columnas cuyo valor es casi siempre el mismo o un conteo trivial, ni «Nota»/texto libre
  irrelevante. Lo secundario va en el drawer de «Ver y editar».
- Nombre de periodo siempre `AAAA-S1` / `AAAA-S2` (nunca `2027-01`).

**Callouts / avisos en línea (2026-11-02)**: todo aviso lleva **ícono Lucide según su tono** y se
escribe con el tag `{% load callout_tags %}{% callout "tono" [title=…] [icon=…] [cls=…] %}…{% endcallout %}`
(markup único en `components/_callout.html`; `partials/info_panel.html` delega en él). Íconos por
tono: `info` → `info` (contexto, instrucciones) · `success` → `circle-check` · `warning` →
`triangle-alert` (requiere atención) · `error` → `circle-alert` · `neutral` → `info`. `icon=` solo
cuando el estado es más específico: `lock` para cerrado/solo lectura, `megaphone` para anuncios
generales. Prohibido escribir la caja a mano (`apps/core/tests/test_callout.py` lo vigila).

Clases canónicas (las mismas del CRM, sin equivalente legado):
- **Card**: `bg-base-100 border border-base-300 rounded-2xl shadow-sm` (la `shadow-sm` es la
  única adición sobre el CRM, aprobada 2026-10-08).
- **Botones**: `btn btn-primary` · `btn btn-outline btn-primary` (secundario) · `btn btn-ghost` ·
  `btn btn-error` · `btn btn-sm btn-soft btn-primary` (acción ligera en tablas).
- **Tamaño de botones (2026-11-02, reemplaza la regla del 2026-10-13)**: los botones del
  **encabezado** de una página o de su tarjeta principal van en **chico** (`btn btn-sm`, y
  `_confirm.html` con `trigger_size="sm"`), igual que filas de tabla, avisos en línea y barras
  densas. Los botones de **pie / terminar** (enviar un formulario, guardar, cerrar, confirmar en un
  modal, la acción principal al fondo de una tarjeta) van en **mediano** (`btn`, sin tamaño).
- **Acciones de fila de CRUD (2026-11-25, regla dura)**: en toda tabla/lista de administración los botones
  **Ver · Editar · Eliminar** son **solo ícono, del mismo tamaño** (`btn btn-ghost btn-circle btn-sm`, ícono de
  18 px) con **tooltip** que dice qué hacen — nunca texto en el botón (ni «Ver», «Editar», «Ver y editar»).
  Íconos fijos: **Ver** `eye` · **Editar** `pencil` (si la pantalla solo tiene un botón: tooltip «Ver y editar») ·
  **Eliminar** `trash-2` en rojo (`text-error`) · reabrir `rotate-ccw` · cerrar `lock` · restablecer contraseña
  `key-round` · activar/desactivar `power`/`power-off`. Se usan los componentes `components/_row_action.html`
  (`kind="view"|"edit"`) y `components/_confirm.html` (eliminar y acciones con confirmación). Prohibido armar un
  `<button class="btn …">Editar</button>` a mano en una fila, usar `confirm()` nativo o mezclar botones con
  texto e íconos en la misma columna de acciones.
- **Botón de crear (2026-11-25, regla dura)**: todo botón que lleva a crear un registro se llama **«Nuevo …» /
  «Nueva …»** (nunca «Crear», «Agregar», «Alta») y lleva **`plus` antes del texto**, chico y primario. Componente
  `components/_create_button.html` (acepta `href`, `hx_get` o `extra_attrs` para abrir un drawer). Los botones
  de crear de un formulario inline (p. ej. «Nuevo perfil») usan el mismo componente con `type="submit"`.
- **Formularios**: `input w-full` · `select w-full` · `textarea w-full` · `file-input w-full`;
  label `fieldset-legend` (o el componente `_form_field`).
- **Badges**: `badge` + `badge-soft badge-{success|warning|error|info}` (o `_badge`).

## 7. Reglas duras (heredadas del CRM)
- Íconos: **solo `window.renderIcons(raíz)`** (`static/js/icons.js`); prohibido
  `lucide.createIcons()` global (ciclo infinito con Alpine).
- Diálogos = modal (`<dialog>`); prohibidos `alert()/confirm()/prompt()` en código nuevo.
- **CRUD de catálogos = drawer** (`components/_drawer.html`, `width_class="w-3/4 max-w-none"`): el índice es
  una tabla con columnas informativas y los botones de ícono **Ver/Editar/Eliminar** por fila (ver §6); **Crear** y **Editar** abren el mismo drawer
  y todo catálogo ofrece las cuatro operaciones (crear, ver, editar, desactivar/eliminar). Excepción:
  **Cuestionarios y Proyectos** son pantallas completas de composición, no drawer.
- Prohibido `style=` inline, emojis como íconos y CSS nuevo fuera de `static/src/input.css`.
- htmx para interacción con el servidor (la vista devuelve un parcial HTML); Alpine solo para
  estado local; nunca `fetch` dentro de Alpine.
- Accesibilidad AA: `aria-label` en botones de solo ícono, foco visible, contraste ≥ 4.5:1 en ambos
  temas (ver tabla de §2; medir al introducir un color o una opacidad nueva).
- Permisos en plantillas: `{% load access_tags %}` y `request.user|can:"clave"`.

## 8. Capa legada `ui-*` (eliminada)
Retirada el 2026-10-08 (fases 3-4): las 553 clases `ui-*` y la paleta cruda se migraron a
daisyUI y tokens con `scripts/migrate_to_daisyui.py`. `ui-*` ya no existe en `input.css`.

## 9. Verificación (sin Node)
Pruebas de vista pytest compactas + revisión en navegador (1440 px y 390 px) cuando el cambio sea
visual; `.\build_css.ps1` tras tocar clases. El agente `frontend-auditor` emite CUMPLE / NO CUMPLE.
