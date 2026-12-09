"""Esquema de Impacto Arena (spec 013): reuniones, matriz de ponderación, promedio ponderado, prompts y carga por reunión."""

from datetime import date
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.arena_impact.models import ImpactScheme, MeetingSeries, SchemeWeight
from apps.catalog.models import Department, EvaluationPeriod
from apps.core.services import arena_impact_meetings as meetings_svc
from apps.core.services import arena_impact_scheme as sch

from .conftest import attendance_md
from .test_views import _as

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def depts(db):
    a, _ = Department.objects.get_or_create(code="TA", defaults=dict(name="Área Prueba A", order=90))
    b, _ = Department.objects.get_or_create(code="TB", defaults=dict(name="Área Prueba B", order=91))
    return [a, b]


@pytest.fixture
def event(db):
    return MeetingSeries.objects.create(name="Evento Prueba", slug="evento-prueba", kind=MeetingSeries.Kind.EVENT,
                                        event_dates=["2026-11-12"])


def _scheme(period):
    return sch.ensure_scheme(period)


def test_combine_renormalizes_and_ignores_zero_weights():
    assert sch.combine([(D(60), D(4)), (D(40), D(2))]) == D("3.20")
    assert sch.combine([(D(60), D(4)), (D(40), None)]) == D("4.00")      # sin datos: se excluye y se renormaliza
    assert sch.combine([(D(0), D(1)), (D(100), D(3))]) == D("3.00")      # 0 % no pesa
    assert sch.combine([(D(50), None)]) is None


def test_matrix_rows_must_sum_100_server_side(series, event, nov_period, depts):
    scheme = _scheme(nov_period)
    meetings = sch.matrix_meetings(scheme)
    ids = {m.slug: m.id for m in meetings}
    bad = {(d.id, ids["junta-semanal"]): D(70) for d in depts}
    bad.update({(d.id, ids["evento-prueba"]): D(20) for d in depts})
    out = sch.save_matrix(scheme, bad)
    assert out["saved"] == 0 and {d.id for d in depts} <= set(out["errors"])
    assert not SchemeWeight.objects.filter(scheme=scheme, department__in=depts, weight_pct__gt=0).exists()
    ok = {(d.id, ids["junta-semanal"]): D(70) for d in depts}
    ok.update({(d.id, ids["evento-prueba"]): D(30) for d in depts})
    for d in sch.departments():          # el resto de áreas existentes se queda con la reunión semanal al 100
        if d not in depts:
            ok[(d.id, ids["junta-semanal"])] = D(100)
    assert sch.save_matrix(scheme, ok)["saved"] > 0
    assert SchemeWeight.objects.get(scheme=scheme, department=depts[0], meeting=event).weight_pct == D("30.00")


def test_frozen_scheme_is_read_only(series, nov_period, depts):
    scheme = _scheme(nov_period)
    sch.freeze(nov_period)
    scheme.refresh_from_db()
    assert scheme.status == "FROZEN"
    with pytest.raises(sch.SchemeError):
        sch.save_matrix(scheme, {})


def test_meeting_form_creates_event_and_blocks_toggle_with_weight(series, depts, nov_period, client):
    client.force_login(_as("tali.t@arena-analytics.com", "talento", role="TALENTO"))
    r = client.post(reverse("arena_impact:meeting_new"), {
        "name": "Be Arena Prueba", "kind": "EVENT", "event_dates_text": "12/11/2026", "attendance_chat": "Be Arena"},
        HTTP_HX_REQUEST="true")
    assert r.status_code == 200
    m = MeetingSeries.objects.get(name="Be Arena Prueba")
    assert m.slug == "be-arena-prueba" and m.event_dates == ["2026-11-12"] and m.is_event
    # sin fechas no se puede crear un evento
    r = client.post(reverse("arena_impact:meeting_new"), {"name": "Sin Fecha", "kind": "EVENT"}, HTTP_HX_REQUEST="true")
    assert not MeetingSeries.objects.filter(name="Sin Fecha").exists()
    scheme = _scheme(nov_period)
    SchemeWeight.objects.create(scheme=scheme, department=depts[0], meeting=m, weight_pct=D(10))
    with pytest.raises(meetings_svc.MeetingError):
        meetings_svc.toggle(m)


def test_prompts_carry_meeting_name_and_key(series, event):
    for kind in ("ATTENDANCE", "JUSTIFICATIONS"):
        text = meetings_svc.render_prompt(kind, event)
        assert "Evento Prueba" in text and "evento-prueba" in text


def test_upload_requires_meeting_and_blocks_key_mismatch(series, event, nov_period, client):
    client.force_login(_as("tali.t@arena-analytics.com", "talento", role="TALENTO"))
    md = attendance_md([("06/11/2026", "S1", "60 min", "Ana Prueba Uno", "10:00", "11:00", "60 min")])
    url = reverse("arena_impact:validate")
    r = client.post(url, {"files": [SimpleUploadedFile("a.md", md.encode())]})
    assert "Elige la reunión" in r.content.decode()
    keyed = md.replace("# Asistencia", "- **Clave:** junta-semanal\n\n# Asistencia", 1)
    r = client.post(url, {"files": [SimpleUploadedFile("a.md", keyed.encode())], "reunion": event.pk})
    assert "Evento Prueba" in r.content.decode() or "junta-semanal" in r.content.decode()
    assert "Procesar" not in r.content.decode()           # no deja procesar un archivo de otra reunión


def test_scheme_page_and_backfill_command(series, nov_period, depts, client, capsys):
    client.force_login(_as("tali.t@arena-analytics.com", "talento", role="TALENTO"))
    assert client.get(reverse("arena_impact:scheme") + f"?periodo={nov_period.pk}").status_code == 200
    assert client.get(reverse("arena_impact:meetings")).status_code == 200
    from django.core.management import call_command

    call_command("impact_scheme_backfill", period=nov_period.name)
    assert "SIMULACIÓN" in capsys.readouterr().out
    assert ImpactScheme.objects.filter(period=nov_period).count() == 1  # la simulación no deja nada nuevo de más
