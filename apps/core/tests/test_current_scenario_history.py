"""Escenario Actual: periodos anteriores se ven como foto de solo lectura (`?periodo=<id>`)."""
from datetime import date

import pytest
from django.urls import reverse

from apps.catalog.models import EvaluationPeriod, ScenarioOption
from apps.evaluations.models import TalentSessionNote


@pytest.mark.django_db
def test_periodo_cerrado_muestra_foto_de_solo_lectura(client, collaborator):
    from django.contrib.auth import get_user_model
    talent_user = get_user_model()(
        email="cs.talento@arena-analytics.com",
        full_name="Talento Prueba", role=get_user_model().Role.TALENTO, is_active=True)
    talent_user.set_unusable_password()
    talent_user.save()
    talent_user.photo_data, talent_user.photo_mime = b"x", "image/jpeg"
    talent_user.save(update_fields=["photo_data", "photo_mime"])
    closed = EvaluationPeriod.objects.create(
        name="2025-S2", start_date=date(2025, 7, 1), end_date=date(2025, 12, 31),
        status=EvaluationPeriod.Status.CERRADO)
    option = ScenarioOption.objects.filter(is_active=True).exclude(order=1).first() \
        or ScenarioOption.objects.create(name="Escalar", order=2, is_active=True)
    TalentSessionNote.objects.create(user=collaborator, period=closed, scenario_actual=option)
    client.force_login(talent_user)
    resp = client.get(reverse("dashboards:current_scenario_board"), {"periodo": closed.pk})
    assert resp.status_code == 200
    assert resp.context["read_only"] is True and resp.context["can_move"] is False
    col = next(c for c in resp.context["columns"] if c["option"] == option)
    assert collaborator in [card["user"] for card in col["cards"]]
