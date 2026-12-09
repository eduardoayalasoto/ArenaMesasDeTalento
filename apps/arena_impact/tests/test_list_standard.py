"""Estándar de listas y filtros (DESIGN_SYSTEM.md §6): componentes únicos, filtrado htmx GET, tabla con foto, paginación htmx."""

import pytest
from django.urls import reverse

from .test_views import _as

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("name", ["learning:people_list", "learning:tracking", "learning:catalog_list"])
def test_learning_lists_use_standard_filter_bar(client, name):
    client.force_login(_as("tali.t@arena-analytics.com", "talento", role="TALENTO"))
    html = client.get(reverse(name)).content.decode()
    assert 'id="filter-form"' in html and "hx-get=" in html and "hx-push-url" in html
    assert "Filtrar</button>" not in html                      # sin botón «Filtrar»
    assert "w-full w-auto" not in html and "pl-9" not in html   # sin los parches viejos


def test_people_list_is_a_table_with_htmx_pagination(client):
    client.force_login(_as("tali.t@arena-analytics.com", "talento", role="TALENTO"))
    html = client.get(reverse("learning:people_list") + "?q=a").content.decode()
    assert "<table" in html and 'id="people-results"' in html
    assert "rounded-2xl shadow-sm p-4 flex items-center gap-3" not in html   # ya no son cards


def test_drawers_follow_standard_width_and_single_column():
    """Ningún include de drawer fuerza ancho propio (salvo size="wide") ni formularios de drawer en columnas."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[3] / "templates"
    for f in root.rglob("*.html"):
        text = f.read_text(encoding="utf-8")
        if f.name != "_drawer.html":
            assert not re.search(r'_drawer\.html" with[^%]*width_class', text), f
        if f.name.endswith("_drawer_form.html") or f.name == "_score_drawer.html":
            assert not re.search(r"lg:grid-cols-3|md:grid-cols-2|sm:grid-cols-2|col-span-2", text), f


def test_review_forms_validate_on_screen_before_post():
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[3] / "templates"
    for name in ("review_form", "complete_form", "direct_form"):
        assert "data-validate" in (root / "learning" / f"{name}.html").read_text(encoding="utf-8")
    assert "form_validate.js" in (root / "base.html").read_text(encoding="utf-8")
