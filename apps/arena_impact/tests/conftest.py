"""Fábricas anonimizadas para las pruebas de Impacto Arena (spec 012). Sin nombres reales."""

from datetime import date, time

import pytest
from django.contrib.auth import get_user_model

from apps.arena_impact.models import ImpactParameterSet, MeetingSeries
from apps.catalog.models import EvaluationPeriod, Project, ProjectMembership
from apps.core.services import arena_attendance_params as ap

User = get_user_model()


def make_user(full_name: str, **kw):
    slug = full_name.lower().replace(" ", ".")
    return User.objects.create_user(email=f"{slug}@arena-analytics.com", password=None, full_name=full_name, **kw)


@pytest.fixture
def series(db):
    s, _ = MeetingSeries.objects.get_or_create(
        name="Junta Semanal Arena Analytics",
        defaults=dict(attendance_chat="Junta Semanal Arena Analytics", justification_chat="Justificaciones",
                      weekdays=[4], start_time=time(10, 0), end_time=time(11, 0)),
    )
    if not ImpactParameterSet.objects.exists():
        ImpactParameterSet.objects.create(version=1, values=dict(ap.DEFAULTS), effective_from=date(2026, 1, 1))
    return s


@pytest.fixture
def nov_period(db):
    p, _ = EvaluationPeriod.objects.get_or_create(
        name="TEST-2026-NOV", defaults=dict(start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
                                            status=EvaluationPeriod.Status.ABIERTO),
    )
    return p


@pytest.fixture
def people(db):
    names = ["Ana Prueba Uno", "Beto Prueba Dos", "Carla Prueba Tres", "Dario Prueba Cuatro",
             "Elena Prueba Cinco", "Fito Prueba Seis"]
    return {n.split()[0].lower(): make_user(n) for n in names}


@pytest.fixture
def team(people):
    lead = people["ana"]
    proj = Project.objects.create(name="Proyecto Prueba Alfa", owner=lead, responsable=lead)
    for k in ("ana", "beto", "carla"):
        ProjectMembership.objects.create(project=proj, user=people[k])
    return proj


def attendance_md(rows, sessions=1):
    """rows: [(fecha, sesion, dur, persona, entrada, salida, tiempo)]"""
    head = ("# Asistencia · Junta Semanal Arena Analytics\n\n- **Periodo:** 01/11/2026 al 30/11/2026\n"
            f"- **Generado:** 03/12/2026 14:00 (hora CDMX)\n- **Sesiones:** {sessions}\n\n"
            "| Fecha | Sesión | Duración sesión | Persona | Entrada | Salida | Tiempo en junta | % de la junta | Conexiones | Observación |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n")
    body = "".join(f"| {f} | {s} | {d} | {p} | {e} | {x} | {t} | 90% | 1 | — |\n" for f, s, d, p, e, x, t in rows)
    return head + body


def justifications_md(rows):
    """rows: [(fecha, enviado, avisa, cubre, equipo, justificacion, original)]"""
    head = ("# Justificaciones · Justificaciones\n\n- **Periodo:** 01/11/2026 al 30/11/2026\n"
            "- **Generado:** 03/12/2026 14:05 (hora CDMX)\n- **Chat leído desde:** 31/08/2026\n\n"
            "| Fecha | Enviado | Avisa | Justifica a | Equipo | Cliente | Justificación | Texto original |\n"
            "|---|---|---|---|---|---|---|---|\n")
    return head + "".join(f"| {f} | {e} | {a} | {c} | {t} | — | {j} | {o} |\n" for f, e, a, c, t, j, o in rows)
