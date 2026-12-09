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
