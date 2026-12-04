"""Flujo de punta a punta con archivos sintéticos y usuarios anonimizados (spec 012, quickstart 2–5, 7)."""

import pytest

from apps.arena_impact.models import JustificationItem, MeetingSession, SessionOutcome
from apps.core.services import arena_attendance_import as imp
from apps.core.services.arena_attendance_parsers import parse_attendance, parse_justifications

from .conftest import attendance_md, justifications_md

pytestmark = pytest.mark.django_db

DAY = "06/11/2026"
SES = "10:01–10:52"


def _attendance():
    rows = [
        (DAY, SES, "0:51", "Ana Prueba Uno", "10:01", "10:52", "0:51"),        # 100 %
        (DAY, SES, "0:51", "Beto Prueba Dos", "10:15", "10:52", "0:37"),        # 72.5 % -> parcial
        (DAY, SES, "0:51", "Carla Prueba", "10:50", "10:52", "0:01"),           # 2 % -> falta (subconjunto de palabras)
        (DAY, SES, "0:51", "Dario Prueba Cuatro", "10:01", "10:52", "0:50"),
        (DAY, SES, "0:51", "Proveedor X (externo)", "10:01", "10:52", "0:50"),
        (DAY, SES, "0:51", "Persona Desconocida", "10:01", "10:52", "0:50"),
        (DAY, "14:17–14:38", "0:21", "Ana Prueba Uno", "14:17", "14:38", "0:21"),  # fuera de la serie
    ]
    return attendance_md(rows, sessions=2)


def _run(batch, **kw):
    for _ in range(10):
        p = imp.process_chunk(batch, **kw)
        if p["finished"]:
            return p
    raise AssertionError("el lote no terminó")


def test_attendance_end_to_end(series, nov_period, people):
    text = _attendance()
    res = parse_attendance(text)
    assert res.ok and len(res.sessions) == 2
    batch, created = imp.create_batch(res, text, series, people["ana"])
    assert created
    p = _run(batch)
    assert p["status"] == "DONE_WITH_PENDING"          # hay un nombre sin asignar
    held = MeetingSession.objects.get(series=series, state="HELD")
    assert held.period == nov_period
    out_of = MeetingSession.objects.get(state="OUT_OF_SERIES")
    states = {o.user.full_name: o.state for o in SessionOutcome.objects.filter(session=held).select_related("user")}
    assert states["Ana Prueba Uno"] == "PRESENT"
    assert states["Beto Prueba Dos"] == "PARTIAL"
    assert states["Carla Prueba Tres"] == "ABSENT"
    assert states["Elena Prueba Cinco"] == "ABSENT"      # no aparece en el reporte
    assert not SessionOutcome.objects.filter(session=out_of).exists()
    # idempotencia
    again, created2 = imp.create_batch(res, text, series, people["ana"])
    assert not created2 and again.pk == batch.pk
    n = SessionOutcome.objects.count()
    imp.process_chunk(batch)
    assert SessionOutcome.objects.count() == n


class FakeInterpreter:
    model = "stub"

    def __init__(self, by_author):
        self.by_author = by_author
        self.calls = 0

    def interpret(self, rows, catalog, session_dates, aliases):
        self.calls += 1
        ids = {c["nombre"]: c["id"] for c in catalog["colaboradores"]}
        proj = {p["nombre"]: p["id"] for p in catalog["proyectos"]}
        out = []
        for r in rows:
            spec = self.by_author[r["avisa"]]
            out.append({
                "fila": r["fila"], "es_aviso": True, "tipo": spec.get("tipo", "NO_ATTEND"),
                "motivo": spec.get("motivo", "CLIENT"),
                "personas": [{"texto": t, "usuario_id": ids.get(n), "confianza": c} for t, n, c in spec.get("personas", [])],
                "proyectos": [{"texto": t, "proyecto_id": proj.get(n), "confianza": c} for t, n, c in spec.get("proyectos", [])],
                "excluir_usuario_ids": [], "fecha_sesion": spec.get("fecha", r["fecha_sesion"]), "nota": "",
            })
        return out


def test_justifications_with_fake_ai(series, nov_period, people, team):
    text = _attendance()
    batch, _ = imp.create_batch(parse_attendance(text), text, series, people["ana"])
    _run(batch)
    held = MeetingSession.objects.get(series=series, state="HELD")
    jtext = justifications_md([
        ("06/11/2026", "05/11/2026 18:00", "Ana Prueba Uno", "equipo alfa", "Alfa", "No asiste: cliente", "texto 1"),
        ("06/11/2026", "06/11/2026 10:30", "Elena Prueba Cinco", "yo", "—", "No asiste: personal", "texto 2"),
        ("06/11/2026", "06/11/2026 09:00", "Fito Prueba Seis", "Dario", "—", "No asiste: personal", "texto 3"),
    ])
    jres = parse_justifications(jtext)
    assert jres.ok and len(jres.justifications) == 3
    jbatch, _ = imp.create_batch(jres, jtext, series, people["ana"])
    fake = FakeInterpreter({
        "Ana Prueba Uno": {"proyectos": [("equipo alfa", "Proyecto Prueba Alfa", 0.95)]},
        "Elena Prueba Cinco": {"personas": [("yo", "Elena Prueba Cinco", 1.0)], "motivo": "PERSONAL"},
        "Fito Prueba Seis": {"personas": [("Dario", "Dario Prueba Cuatro", 0.9)], "motivo": "PERSONAL"},
    })
    _run(jbatch, interpreter=fake)
    states = {o.user.full_name: o for o in SessionOutcome.objects.filter(session=held).select_related("user")}
    # Beto era PARCIAL sin aviso; con aviso por equipo (anticipado) pasa a PARCIAL_JUSTIFICADO. Ana presente: aviso «innecesario».
    assert states["Beto Prueba Dos"].state == "PARTIAL_JUSTIFIED"
    assert states["Ana Prueba Uno"].state == "PRESENT" and states["Ana Prueba Uno"].flags.get("unneeded_notice")
    assert states["Carla Prueba Tres"].state == "ABSENCE_JUSTIFIED"      # miembro del equipo
    assert states["Elena Prueba Cinco"].state == "ABSENT"                # aviso 10:30 = fuera del margen de 10 min
    assert states["Elena Prueba Cinco"].flags.get("late_notice")
    # tercero que no es líder: se queda por confirmar y no justifica
    third = JustificationItem.objects.get(user=people["dario"])
    assert third.status == "TO_CONFIRM"
    assert states["Dario Prueba Cuatro"].state == "PRESENT"
    # idempotencia: reprocesar no duplica ni vuelve a llamar a la IA para filas hechas
    calls = fake.calls
    imp.process_chunk(jbatch, interpreter=fake)
    assert fake.calls == calls
    assert JustificationItem.objects.filter(justification__batch=jbatch).count() == 5


def test_without_api_key_notices_stay_pending(series, nov_period, people, settings):
    settings.ANTHROPIC_API_KEY = ""
    text = _attendance()
    batch, _ = imp.create_batch(parse_attendance(text), text, series, people["ana"])
    _run(batch)
    jtext = justifications_md([("06/11/2026", "05/11/2026 18:00", "Ana Prueba Uno", "Ana", "—", "No asiste: x", "t")])
    jbatch, _ = imp.create_batch(parse_justifications(jtext), jtext, series, people["ana"])
    p = _run(jbatch)
    assert p["status"] == "DONE_WITH_PENDING" and "clave de la IA" in p["stats"].get("ai_error", "")
    assert not JustificationItem.objects.exists()
