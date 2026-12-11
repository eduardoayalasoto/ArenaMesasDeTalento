"""Arena Learn como factor de Impacto Arena (spec 014): criterios por reglas, columna en la matriz y cálculo."""

from datetime import date, datetime
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.arena_impact.models import LearnCondition, LearnCriteria, LearnRule, LearnScore
from apps.catalog.models import Area, Department
from apps.core.services import arena_impact_scheme as sch
from apps.core.services import arena_learn_scoring as learn
from apps.learning.models import CourseKind, CourseRequest

from .conftest import make_user
from .test_views import _as

pytestmark = pytest.mark.django_db
D = Decimal


def _course(user, *, kind=CourseKind.ESTRUCTURADO, day=date(2026, 11, 10), hours=None, name="Curso Prueba"):
    return CourseRequest.objects.create(
        user=user, name=name, provider="Proveedor Prueba", kind=kind, status=CourseRequest.Status.VALIDADA,
        closed_at=timezone.make_aware(datetime(day.year, day.month, day.day, 12)), duration_hours=hours)


def _criteria(period):
    """Semestre de ejemplo: certificación = 4, al menos un curso = 3, nada = 0."""
    c = LearnCriteria.objects.create(period=period, base_grade=0)
    top = LearnRule.objects.create(criteria=c, grade=4)
    LearnCondition.objects.create(rule=top, metric="COURSES", minimum=1, kind=CourseKind.CERTIFICACION)
    mid = LearnRule.objects.create(criteria=c, grade=3)
    LearnCondition.objects.create(rule=mid, metric="COURSES", minimum=1)
    return c


def test_highest_met_rule_wins_and_base_applies(nov_period, people):
    _criteria(nov_period)
    cert, plain, none = people["ana"], people["beto"], people["carla"]
    _course(cert, kind=CourseKind.CERTIFICACION)
    _course(plain)
    _course(none, day=date(2026, 6, 1))                     # fuera del periodo: no cuenta
    got = learn.scores_for(nov_period, [cert.id, plain.id, none.id])
    assert got[cert.id][0] == D(4) and got[plain.id][0] == D(3) and got[none.id][0] == D(0)
    assert got[none.id][1]["base"] is True


def test_conditions_are_anded_and_can_target_hours_tag_or_course(nov_period, people):
    c = LearnCriteria.objects.create(period=nov_period, base_grade=1)
    rule = LearnRule.objects.create(criteria=c, grade=4)
    LearnCondition.objects.create(rule=rule, metric="COURSES", minimum=2)
    LearnCondition.objects.create(rule=rule, metric="HOURS", minimum=10)
    LearnRule.objects.create(criteria=c, grade=3)                       # regla sin condiciones: nunca se cumple
    ana = people["ana"]
    _course(ana, hours=D("4"))
    assert learn.scores_for(nov_period, [ana.id])[ana.id][0] == D(1)    # 1 curso y 4 h: no llega
    _course(ana, hours=D("8"), name="Otro Curso")
    assert learn.scores_for(nov_period, [ana.id])[ana.id][0] == D(4)    # 2 cursos y 12 h


def test_no_criteria_means_no_learn_scores(nov_period, people):
    assert learn.scores_for(nov_period, [people["ana"].id]) == {}


def test_matrix_row_includes_learn_and_feeds_the_calculated_score(series, nov_period, people):
    dept, _ = Department.objects.get_or_create(code="TL", defaults=dict(name="Área Learn Prueba", order=95))
    area = Area.objects.create(code="TLA", name="Posición Learn", department=dept)
    ana = people["ana"]
    ana.area = area
    ana.save(update_fields=["area"])
    _criteria(nov_period)
    _course(ana, kind=CourseKind.CERTIFICACION)
    scheme = sch.ensure_scheme(nov_period)
    meetings = sch.matrix_meetings(scheme)
    values = {}
    for d in sch.departments():
        for m in meetings:
            values[(d.id, m.id)] = D(100) if (d != dept and m.id == meetings[0].id) else D(0)
        values[(d.id, sch.LEARN)] = D(0)
    values[(dept.id, meetings[0].id)], values[(dept.id, sch.LEARN)] = D(70), D(30)
    assert sch.validate_values(values, sch.departments(), meetings) == {}
    values[(dept.id, sch.LEARN)] = D(20)                                     # 70 + 20: no cierra en 100
    assert dept.id in sch.validate_values(values, sch.departments(), meetings)
    values[(dept.id, sch.LEARN)] = D(30)
    assert sch.save_matrix(scheme, values)["saved"] > 0
    assert scheme.learn_weights.get(department=dept).weight_pct == D("30.00")
    res = ana.impact_results.get(period=nov_period)
    # sin sesiones de la reunión, solo Arena Learn tiene dato: se renormaliza y pesa todo
    assert res.calculated == D("4.00")
    assert any(b["meeting"] == "Arena Learn" and b["score"] == 4.0 for b in res.breakdown["meetings"])
    assert LearnScore.objects.get(period=nov_period, user=ana).score == D(4)


def test_learn_weight_defaults_to_zero_and_does_not_change_existing_rows(series, nov_period):
    scheme = sch.ensure_scheme(nov_period)
    _meetings, rows = sch.build_matrix(scheme)
    assert all(r["learn"] == D(0) for r in rows)


def test_learn_crud_screens_and_permissions(nov_period, client):
    talento = _as("tali.l@arena-analytics.com", "talento", role="TALENTO")
    client.force_login(talento)
    assert client.get(reverse("arena_impact:learn")).status_code == 200
    r = client.post(reverse("arena_impact:learn_new"), {"period": nov_period.pk}, HTTP_HX_REQUEST="true")
    assert r.status_code == 200 and LearnCriteria.objects.filter(period=nov_period).count() == 1
    c = LearnCriteria.objects.get(period=nov_period)
    again = client.post(reverse("arena_impact:learn_new"), {"period": nov_period.pk}, HTTP_HX_REQUEST="true")
    assert LearnCriteria.objects.filter(period=nov_period).count() == 1 and again.status_code == 200
    client.post(reverse("arena_impact:learn_rule_add", args=[c.pk]), {"grade": "4"}, HTTP_HX_REQUEST="true")
    rule = c.rules.get()
    bad = client.post(reverse("arena_impact:learn_condition_add", args=[rule.pk]),
                      {f"r{rule.pk}-metric": "COURSES", f"r{rule.pk}-minimum": "0"}, HTTP_HX_REQUEST="true")
    assert "Debe ser mayor a 0" in bad.content.decode() and not rule.conditions.exists()
    client.post(reverse("arena_impact:learn_condition_add", args=[rule.pk]),
                {f"r{rule.pk}-metric": "COURSES", f"r{rule.pk}-minimum": "1", f"r{rule.pk}-kind": "CERTIFICACION"},
                HTTP_HX_REQUEST="true")
    assert rule.conditions.get().kind == "CERTIFICACION"
    client.post(reverse("arena_impact:learn_save", args=[c.pk]), {"base_grade": "1", "note": "x"}, HTTP_HX_REQUEST="true")
    c.refresh_from_db()
    assert c.base_grade == 1
    client.post(reverse("arena_impact:learn_condition_delete", args=[rule.conditions.get().pk]), HTTP_HX_REQUEST="true")
    assert not rule.conditions.exists()
    # un periodo cerrado no se edita
    nov_period.status = "CERRADO"
    nov_period.save(update_fields=["status"])
    r = client.post(reverse("arena_impact:learn_rule_add", args=[c.pk]), {"grade": "2"}, HTTP_HX_REQUEST="true")
    assert r.status_code == 403 and c.rules.count() == 1


@pytest.mark.parametrize("slug,role", [("colaborador", "COLABORADOR"), ("lead", "COLABORADOR"), ("director", "DIRECTOR")])
def test_only_talento_manages_learn_criteria(client, slug, role):
    client.force_login(_as(f"{slug}.learn@arena-analytics.com", slug, role=role))
    assert client.get(reverse("arena_impact:learn")).status_code == 403
    assert client.post(reverse("arena_impact:learn_new")).status_code == 403


def test_create_copies_rules_from_previous_period(nov_period):
    from apps.catalog.models import EvaluationPeriod

    _criteria(nov_period)
    nxt = EvaluationPeriod.objects.create(name="TEST-2027-S1", start_date=date(2027, 1, 1), end_date=date(2027, 6, 30),
                                          status=EvaluationPeriod.Status.CERRADO)
    copy = learn.create_criteria(nxt, user=make_user("Zeta Prueba Siete"))
    assert copy.rules.count() == 2 and sum(r.conditions.count() for r in copy.rules.all()) == 2
    with pytest.raises(learn.LearnError):
        learn.create_criteria(nxt, user=None)
