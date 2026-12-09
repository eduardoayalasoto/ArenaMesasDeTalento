#!/usr/bin/env python3
"""PreToolUse hook (Write|Edit): recordatorio no-bloqueante de DESIGN_SYSTEM.md (y docs/PLAN_MIGRACION_DISENO.md).

Se dispara cuando Claude escribe/edita un archivo bajo `templates/` o
`static/css/` (cualquier vista nueva o layout visual). Inyecta contexto
adicional al modelo -- nunca bloquea la operacion ni pide confirmacion.

Ver CLAUDE.md ("Skills obligatorios para todo cambio visual") y
DESIGN_SYSTEM.md (y docs/PLAN_MIGRACION_DISENO.md). Configurado en .claude/settings.json bajo hooks.PreToolUse.
"""
import json
import sys

REMINDER = (
    "Recordatorio DESIGN_SYSTEM (no bloqueante): estas por escribir/editar un archivo visual ({path}).\n"
    "1) DESIGN_SYSTEM.md es ley (daisyUI 5 + tema arena, tokens semanticos, marca arenatalento); plan y fase vigente en docs/PLAN_MIGRACION_DISENO.md.\n"
    "2) Busca primero en templates/components/ antes de inventar markup; nada de clases legadas ui-* ni de la escala arena-* en codigo nuevo.\n"
    "3) Menu = apps/core/navigation.py (nunca condiciones de menu en plantillas); permisos con request.user|can:'clave' (spec 005).\n"
    "4) Iconos solo con window.renderIcons(); sin style= inline, emojis ni confirm()/alert().\n"
    "5) CRUD: acciones de fila Ver/Editar/Eliminar = solo icono con tooltip, mismo tamano (components/_row_action.html, _confirm.html); crear = '+ Nuevo ...' (components/_create_button.html).\n"
    "6) LISTAS/FILTROS/CAMPOS (DESIGN_SYSTEM.md §6 'Estandar de listas, filtros y campos'): usa {% filter_bar %} + components/_search_input.html + _select_filter.html + _pagination.html (htmx GET en vivo; SIN boton Filtrar ni POST). Personas/registros = TABLA con foto y _row_action (NUNCA cards). Acciones de pagina btn-sm a la derecha, un solo primario. PROHIBIDO flex-wrap con min-w/flex-1, w-auto en selects, relative+pl-9 para buscadores. Mide a 1280 y 768 px.\n"
    "6b) DRAWERS (DESIGN_SYSTEM.md): _drawer.html = 1/3 de pantalla, UNA columna de campos a ancho completo, sin width_class ni grid-cols-2 en campos.
"
    "6c) EDICION EN LINEA: un campo suelto se guarda solo con htmx (hx-trigger=change + toast); prohibido boton Guardar para un solo campo.
"
    "6d) CAMPOS: usa {% form_fields form %} (3 cols; campo=1 col, texto largo=2, NUNCA ancho completo) y help_text en TODO campo (icono i con tooltip).
"
    "6e) INDICE/CRUD: invoca la skill arena-crud-screen (titulo+descripcion, boton + Nuevo SIEMPRE visible, filter_bar, tabla sin scroll X con pills, Acciones solo icono, drawer 1/3). Sin texto (opcional): asterisco solo en obligatorios.
"
    "7) Si tocas navbar, layout o cards, invoca los skills daisyui y frontend-design; corre build_css.ps1 tras cambiar clases."
)

# Rutas (relativas a la raiz del repo) que disparan el recordatorio.
WATCHED_PREFIXES = ("templates/", "static/css/")


def should_remind(file_path: str) -> bool:
    if not file_path:
        return False
    normalized = file_path.replace("\\", "/")
    # Busca el prefijo en cualquier punto de la ruta (funciona con rutas
    # absolutas de Windows y con rutas relativas al repo).
    return any(prefix in normalized for prefix in WATCHED_PREFIXES) and normalized.endswith(
        (".html", ".css")
    )


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0

    tool_input = payload.get("tool_input") or {}
    file_path = tool_input.get("file_path", "")

    if not should_remind(file_path):
        return 0

    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": REMINDER.format(path=file_path),
        }
    }
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
