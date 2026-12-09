"""Tag `{% form_fields form %}`: cuadrícula estándar de campos de crear/editar (DESIGN_SYSTEM.md §6 «Campos y formularios»).

Reglas que impone (no se rompen por pantalla):
- 3 columnas en escritorio, 2 en tablet, 1 en móvil. Un campo ocupa 1 columna; los textos largos (áreas de texto,
  `wide=`) ocupan 2. **Nunca el ancho completo de la fila.**
- Cada etiqueta lleva el asterisco de obligatorio pegado y, si el campo tiene `help_text`, un ícono «i» con tooltip.
- Errores del servidor debajo del campo.

    {% load form_tags %}
    {% form_fields form wide="name url" order="name kind provider url" exclude="justification" required="name" %}
"""
from django import forms, template
from django.template.loader import render_to_string

register = template.Library()


@register.simple_tag
def form_fields(form, wide="", only="", exclude="", order="", required=""):
    wide_names, skip = set(wide.split()), set(exclude.split())
    force_required = set(required.split())
    if only:
        names = only.split()
    else:
        names = order.split()
        names += [n for n in form.fields if n not in names]
    cells = []
    for name in names:
        if name in skip or name not in form.fields:
            continue
        bf = form[name]
        if bf.is_hidden:
            continue
        is_wide = name in wide_names or isinstance(bf.field.widget, forms.Textarea)
        cells.append({
            "field": bf,
            "wide": is_wide,
            "required": bf.field.required or name in force_required,
            "help": bf.help_text,
            "checkbox": getattr(bf.field.widget, "input_type", "") == "checkbox",
        })
    return render_to_string("components/_form_fields.html", {"cells": cells})
