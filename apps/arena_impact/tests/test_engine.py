"""Analizadores, coincidencia de nombres y reglas del motor (bordes de umbrales y margen de avisos)."""

from datetime import date, datetime, time
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError

from apps.core.services import arena_attendance_engine as engine
from apps.core.services import arena_attendance_matching as m
from apps.core.services import arena_attendance_params as ap
from apps.core.services.arena_attendance_parsers import CDMX, parse_attendance, parse_justifications

from .conftest import attendance_md, justifications_md


def test_attendance_parser_errors_and_warnings():
    assert not parse_attendance("hola").ok
    bad = attendance_md([("32/13/2026", "10:00–11:00", "1:00", "X", "10:00", "11:00", "1:00")])
    assert "Fecha inválida" in parse_attendance(bad).errors[0][1]
    over = attendance_md([("06/11/2026", "10:00–11:00", "1:00", "X", "10:00", "11:00", "1:30")])
    assert "supera la duración" in parse_attendance(over).errors[0][1]
    back = attendance_md([("06/11/2026", "10:00–11:00", "1:00", "X", "10:30", "10:10", "0:10")])
    assert "anterior a la entrada" in parse_attendance(back).errors[0][1]
    mismatch = attendance_md([("06/11/2026", "10:00–11:00", "1:00", "X (externo)", "10:00", "11:00", "1:00")], sessions=3)
    res = parse_attendance(mismatch)
    assert res.ok and res.attendance[0].is_external and "declara 3 sesiones" in res.warnings[0]
    empty = "# Asistencia · Chat\n\n- **Periodo:** 01/11/2026 al 30/11/2026\n\nSin sesiones con reporte de asistencia en el periodo revisado.\n"
    assert parse_attendance(empty).ok and parse_attendance(empty).attendance == []


def test_justifications_parser_kinds_and_optional_columns():
    text = justifications_md([
        ("06/11/2026", "05/11/2026 18:00", "A B", "A", "—", "Llega tarde: cliente", "t"),
        ("13/11/2026", "—", "A B", "A", "—", "Estaré en otra oficina", "t"),
    ])
    res = parse_justifications(text)
    assert [r.kind for r in res.justifications] == ["LATE", "UNKNOWN"]
    assert res.justifications[0].sent_at.tzinfo is not None and res.justifications[1].sent_at is None
    assert not parse_justifications(attendance_md([])).ok


def test_name_matching_is_conservative():
    users = [SimpleNamespace(id=1, full_name="Ana María Pérez López"), SimpleNamespace(id=2, full_name="Ana Gómez Ruiz"),
             SimpleNamespace(id=3, full_name="Luis Ruiz Sosa"), SimpleNamespace(id=4, full_name="Mario Ruiz Díaz")]
    index = m.build_index(users)
    names = {u.id: m.normalize(u.full_name) for u in users}
    mp = lambda raw, **kw: m.match_person(raw, index, names, kw.pop("aliases", {}), **kw)  # noqa: E731
    assert m.normalize("Pérez López, Ana María") == "ana maria perez lopez"
    assert mp("Ana María Pérez").status == "CONFIRMED" and mp("Ana María Pérez").user_id == 1
    assert mp("ana perez").user_id == 1                       # subconjunto de palabras, candidato único
    assert mp("Ruiz").status == "AMBIGUOUS"                   # 3 Ruiz: nunca adivina
    assert mp("Luis").status == "SUGGESTED"                   # una palabra, único -> por confirmar
    assert mp("Zoe Nadie").status == "UNASSIGNED"
    assert mp("Proveedor (externo)", is_external=True).status == "EXTERNAL"
    assert mp("Ruiz", aliases={"ruiz": 3}).user_id == 3       # alias confirmado gana


P = ap.Params()


def _cell(pct, items=(), params=P):
    session = SimpleNamespace(date=date(2026, 11, 6), series=SimpleNamespace(start_time=time(10, 0)), reference_min=60)
    return engine.compute_cell(session, 1, Decimal(str(pct)), list(items), params)


def _item(sent, *, kind="NO_ATTEND", status="ACCEPTED", reason="CLIENT", decided=None):
    return SimpleNamespace(id=1, status=status, reason=reason, kind=kind, decided_by_id=decided,
                           justification=SimpleNamespace(sent_at=sent))


def test_state_table_thresholds():
    assert _cell("74.9").state == "PARTIAL" and _cell("75").state == "PRESENT"
    assert _cell("24.9").state == "ABSENT" and _cell("25").state == "PARTIAL"
    assert _cell(0).state == "ABSENT"
    c = _cell(50)
    assert c.credit == Decimal("0.5") and c.counts


def test_notice_margin_and_justified_states():
    before = datetime(2026, 11, 5, 18, 0, tzinfo=CDMX)
    assert _cell(10, [_item(before)]).state == "ABSENCE_JUSTIFIED"
    assert _cell(60, [_item(before)]).state == "PARTIAL_JUSTIFIED"
    just = _cell(10, [_item(before)])
    assert not just.counts                                    # neutral: sale del denominador
    ok = datetime(2026, 11, 6, 10, 10, tzinfo=CDMX)           # justo en el margen de 10 min
    late = datetime(2026, 11, 6, 10, 12, tzinfo=CDMX)
    assert _cell(0, [_item(ok)]).state == "ABSENCE_JUSTIFIED"
    c = _cell(0, [_item(late)])
    assert c.state == "ABSENT" and c.flags["late_notice"]
    assert _cell(0, [_item(late, decided=7)]).state == "ABSENCE_JUSTIFIED"       # aceptación manual
    assert _cell(0, [_item(before, kind="POSTERIOR")]).state == "ABSENT"
    assert _cell(0, [_item(before, status="TO_CONFIRM")]).state == "ABSENT"
    assert _cell(100, [_item(before)]).flags["unneeded_notice"]
    unverified = _cell(0, [_item(None)])
    assert unverified.state == "ABSENCE_JUSTIFIED" and unverified.flags["unverified_deadline"]
    assert _cell(0, [_item(None)], ap.Params({"missing_sent_at": "reject"})).state == "ABSENT"
    counts = ap.Params({"justified_treatment": "counts_as_attendance"})
    cell = _cell(0, [_item(before)], counts)
    assert cell.credit == 1 and cell.counts


def test_score_methods_and_parameter_validation():
    assert engine.score_from_rate(Decimal("0.5"), P) == Decimal("2.50") and engine.score_from_rate(None, P) is None
    bands = ap.Params({"score_method": "bands"})
    assert engine.score_from_rate(Decimal("0.95"), bands) == Decimal("4.00")
    assert engine.score_from_rate(Decimal("0.1"), bands) == Decimal("1.00")
    for bad in ({"absent_threshold_pct": 80}, {"partial_credit": 2}, {"reference": "x"}, {"notice_margin_min": -1},
                {"score_method": "bands", "bands": [[0.9, 4], [0.1, 1]]}):
        with pytest.raises(ValidationError):
            ap.validate(bad)
    assert ap.validate({}).present == 75


def test_time_off_item_needs_no_notice_time_even_if_unverified_is_rejected():
    off = _item(None, reason="TIME_OFF")
    off.source = "RULE"
    reject = ap.Params({"missing_sent_at": "reject"})
    cell = _cell(0, [off], reject)
    assert cell.state == "ABSENCE_JUSTIFIED" and not cell.flags.get("unverified_deadline")
