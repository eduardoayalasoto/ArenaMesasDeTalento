"""Tag de bloque `{% filter_bar %}`: la barra de filtros estándar de toda pantalla de lista (DESIGN_SYSTEM.md §6).

Cuadrícula de 4 columnas (2 en tablet, 1 en móvil), cada control a ancho completo de su celda, filtrado en vivo
por htmx (GET + parcial, sin botón «Filtrar» ni POST) y URL compartible. El markup vive en
templates/components/_filter_bar.html; el tag existe porque `{% include %}` no admite contenido como cuerpo.

    {% filter_bar url=list_url target="#people-results" %}
      {% include "components/_search_input.html" with name="q" value=q placeholder="Buscar persona…" %}
      {% include "components/_select_filter.html" with name="area" all_label="Todas las áreas" options=area_options selected=area %}
    {% endfilter_bar %}
"""
from django import template
from django.template.loader import render_to_string

register = template.Library()


class FilterBarNode(template.Node):
    def __init__(self, kwargs, nodelist):
        self.kwargs, self.nodelist = kwargs, nodelist

    def render(self, context):
        options = {k: v.resolve(context) for k, v in self.kwargs.items()}
        return render_to_string("components/_filter_bar.html", {
            "url": options.get("url", ""), "target": options.get("target", ""),
            "cols": options.get("cols", 4), "clear_url": options.get("clear_url", ""),
            "body": self.nodelist.render(context),
        })


@register.tag
def filter_bar(parser, token):
    """{% filter_bar url=... target="#id" [cols=3|4] [clear_url=...] %}...{% endfilter_bar %}"""
    bits = token.split_contents()[1:]
    kwargs = template.base.token_kwargs(list(bits), parser)
    if len(kwargs) != len(bits) or not {"url", "target"} <= set(kwargs):
        raise template.TemplateSyntaxError("filter_bar requiere url= y target=")
    nodelist = parser.parse(("endfilter_bar",))
    parser.delete_first_token()
    return FilterBarNode(kwargs, nodelist)
