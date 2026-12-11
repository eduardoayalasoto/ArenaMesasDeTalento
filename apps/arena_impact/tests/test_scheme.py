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
        "name": "Be Arena Prueba", "kind": "EVENT", "event_dates_text": "12/11/2026"},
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
    assert client.get(reverse("arena_impact:scheme")).status_code == 200
    assert client.get(reverse("arena_impact:meetings")).status_code == 200
    # CRUD 1 a 1: se crea una sola vez por periodo, se abre en drawer y no existe eliminar
    resp = client.post(reverse("arena_impact:scheme_new"), {"period": nov_period.pk}, HTTP_HX_REQUEST="true")
    assert resp.status_code == 200 and ImpactScheme.objects.filter(period=nov_period).count() == 1
    again = client.post(reverse("arena_impact:scheme_new"), {"period": nov_period.pk}, HTTP_HX_REQUEST="true")
    assert "todavía no tenga esquema" in again.content.decode() and ImpactScheme.objects.filter(period=nov_period).count() == 1
    sc = ImpactScheme.objects.get(period=nov_period)
    assert client.get(reverse("arena_impact:scheme_edit", args=[sc.pk]), HTTP_HX_REQUEST="true").status_code == 200
    assert "<table" in client.get(reverse("arena_impact:scheme")).content.decode()
    from django.core.management import call_command

    call_command("impact_scheme_backfill", period=nov_period.name)
    assert "SIMULACIÓN" in capsys.readouterr().out
    assert ImpactScheme.objects.filter(period=nov_period).count() == 1


def test_scores_vertical_list_adjust_publish(series, nov_period, depts, client):
    """Junta Semanal de punta a punta: calificaciones -> ajuste con tope -> publicación al pilar."""
    from apps.arena_impact.models import ImpactResult
    from apps.core.services import arena_attendance_engine as engine
    from apps.evaluations.models import ArenaImpactScore

    from .conftest import make_user

    talento = _as("tali.t@arena-analytics.com", "talento", role="TALENTO")
    client.force_login(talento)
    person = make_user("Ana Prueba Uno")
    person.area = None
    scheme = _scheme(nov_period)
    engine.recompute_scores(nov_period)
    res = ImpactResult.objects.filter(period=nov_period, user=person).first() or ImpactResult.objects.create(
        period=nov_period, user=person, department=depts[0], calculated=D("3.00"), final_score=D("3.00"), status="OK")
    res.calculated, res.final_score, res.status = D("2.00"), D("2.00"), "OK"
    res.save()
    assert client.get(reverse("arena_impact:scores") + f"?period={nov_period.pk}").status_code == 200
    assert client.get(reverse("arena_impact:score_detail", args=[res.pk])).status_code == 200
    bad = client.post(reverse("arena_impact:score_adjust", args=[res.pk]), {"mode": "DELTA", "value": "1.5", "reason": "x"})
    assert "no puede superar" in bad.content.decode()
    ok = client.post(reverse("arena_impact:score_adjust", args=[res.pk]), {"mode": "DELTA", "value": "0.5", "reason": "Liderazgo"})
    res.refresh_from_db()
    assert res.final_score == D("2.50") and ok.status_code == 200
    r = client.post(reverse("arena_impact:scores_publish"), {"period": nov_period.pk})
    assert r.status_code == 200
    assert ArenaImpactScore.objects.get(user=person, period=nov_period).score == D("2.50")
    assert client.get(reverse("arena_impact:scores_publish") + f"?period={nov_period.pk}").status_code == 200
    assert client.get(reverse("arena_impact:scores_export") + f"?period={nov_period.pk}").status_code == 200


def test_meetings_catalog_is_an_index_with_drawer_and_safe_removal(series, event, nov_period, client):
    client.force_login(_as("tali.t@arena-analytics.com", "talento", role="TALENTO"))
    html = client.get(reverse("arena_impact:meetings")).content.decode()
    assert "<table" in html and 'id="meeting-results"' in html and 'id="filter-form"' in html
    assert "Evento Prueba" in html and "Junta Semanal" in html
    assert client.get(reverse("arena_impact:meeting_edit", args=[event.pk]), HTTP_HX_REQUEST="true").status_code == 200
    from datetime import time

    from apps.arena_impact.models import MeetingSession

    MeetingSession.objects.create(series=series, date=date(2026, 11, 6), reported_start=time(10, 0),
                                  reported_end=time(11, 0), period=nov_period)
    assert client.post(reverse("arena_impact:meeting_delete", args=[series.pk])).status_code == 302
    assert MeetingSeries.objects.filter(pk=series.pk).exists()           # con historial no se elimina
    client.post(reverse("arena_impact:meeting_delete", args=[event.pk]))
    assert not MeetingSeries.objects.filter(pk=event.pk).exists()        # sin sesiones ni ponderación sí


def test_editing_an_existing_meeting_saves_and_explains_what_is_missing(series, nov_period, client):
    """Regresión: guardar una reunión existente daba 500 (se leían errores antes de fijar el horario anterior)."""
    from datetime import time

    from apps.arena_impact.models import MeetingSession

    client.force_login(_as("tali.g@arena-analytics.com", "talento", role="TALENTO"))
    MeetingSession.objects.create(series=series, date=date(2026, 11, 6), reported_start=time(10, 0),
                                  reported_end=time(11, 0), period=nov_period)
    url = reverse("arena_impact:meeting_edit", args=[series.pk])
    data = {"name": series.name, "kind": "SERIES", "weekdays": ["0"], "start_time": "10:00", "end_time": "11:00"}
    r = client.post(url, data, HTTP_HX_REQUEST="true")
    assert r.status_code == 200 and "Marca esta casilla para confirmar" in r.content.decode()   # explica por qué no guarda
    r = client.post(url, {**data, "confirm_reclassify": "on"}, HTTP_HX_REQUEST="true")
    series.refresh_from_db()
    assert r.status_code == 200 and series.weekdays == [0]
