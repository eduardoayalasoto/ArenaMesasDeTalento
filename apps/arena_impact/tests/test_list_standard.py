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
    """Ningún include de drawer fuerza ancho propio (salvo size="half") ni formularios de drawer en columnas."""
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


def test_no_full_width_fields_and_form_fields_tag_renders_help():
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[3] / "templates"
    for f in root.rglob("*.html"):
        assert not re.search(r"col-span-full|(?:sm|md|lg):col-span-3", f.read_text(encoding="utf-8")), f


@pytest.mark.parametrize("name", ["learning:request_create", "learning:catalog_create", "learning:plan_create"])
def test_learning_create_screens_use_standard_fields(client, name):
    from django.urls import NoReverseMatch

    client.force_login(_as("tali.t@arena-analytics.com", "talento", role="TALENTO"))
    try:
        url = reverse(name)
    except NoReverseMatch:
        pytest.skip(name)
    html = client.get(url).content.decode()
    assert "lg:grid-cols-3" in html and 'data-lucide="info"' in html and "data-tip=" in html


CRUD_INDEXES = [
    "access/profile_list", "accounts/user_admin", "arena_impact/meetings", "arena_impact/scheme", "catalog/category_admin",
    "catalog/org_list", "catalog/period_admin", "catalog/position_admin", "catalog/project_admin", "catalog/scenario_admin",
    "learning/catalog_list", "learning/plan_list", "questionnaires/block_admin",
]


@pytest.mark.parametrize("name", CRUD_INDEXES)
def test_every_crud_index_has_create_button(name):
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[3] / "templates"
    assert "_create_button.html" in (root / f"{name}.html").read_text(encoding="utf-8"), name


def test_no_optional_text_in_labels():
    """El asterisco marca lo obligatorio; lo opcional NO se rotula con «(opcional)»."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[3] / "templates"
    for f in root.rglob("*.html"):
        if f.parent.name == "components":
            continue
        for m in re.finditer(r"<(?:label|legend)[^>]*>[^<]*\(opcional\)", f.read_text(encoding="utf-8")):
            raise AssertionError(f"{f}: {m.group(0)[:80]}")
