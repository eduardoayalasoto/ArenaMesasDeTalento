"""Matriz de asistencia (persona × sesión) con filtros, tasa y score sugerido (spec 012 §10)."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.core.services import arena_attendance_engine as engine
from apps.core.services import arena_attendance_params as ap

STATE_LABELS = {
    "PRESENT": "Presente", "PARTIAL": "Parcial", "PARTIAL_JUSTIFIED": "Parcial justificado",
    "ABSENCE_JUSTIFIED": "Ausencia justificada", "ABSENT": "Falta", "NOT_APPLICABLE": "No aplica",
}
STATE_STYLE = {  # estado -> (ícono Lucide, clase de color daisyUI)
    "PRESENT": ("check", "text-success"), "PARTIAL": ("timer-off", "bg-warning/25 text-base-content"),
    "PARTIAL_JUSTIFIED": ("file-clock", "text-info"), "ABSENCE_JUSTIFIED": ("file-check", "text-info"),
    "ABSENT": ("x", "text-error"), "NOT_APPLICABLE": ("minus", "text-base-content/75"),
}
TIME_OFF_STYLE = ("parasol", "text-secondary")   # ausencia cubierta por un «day off» aprobado en Odoo
TIME_OFF_LABEL = "Vacaciones"


def cell_style(outcome) -> dict:
    """Ícono, color y texto de una celda. Un «day off» de Odoo se distingue de una justificación escrita."""
    state = outcome.effective_state
    icon, tone = STATE_STYLE.get(state, STATE_STYLE["NOT_APPLICABLE"])
    label = STATE_LABELS.get(state, "")
    item = outcome.item
    if state == "ABSENCE_JUSTIFIED" and not outcome.override_state and item is not None and item.reason == "TIME_OFF":
        (icon, tone), label = TIME_OFF_STYLE, TIME_OFF_LABEL
    return {"icon": icon, "tone": tone, "label": label}


@dataclass
class Row:
    user: object
    cells: dict = field(default_factory=dict)      # session_id -> outcome
    slots: list = field(default_factory=list)      # outcome o None, alineado con las sesiones
    rate: Decimal | None = None
    faults: Decimal | None = None                  # Σ(1 − crédito) de las sesiones que cuentan
    score: Decimal | None = None                   # calificación de ESTA reunión según sus bandas de faltas
    counted: int = 0
    small_sample: bool = False
    not_applicable: bool = False                   # el área de la persona pondera 0 % esta reunión


@dataclass
class Matrix:
    period: object
    sessions: list
    rows: list
    pending: dict
    params: object
    gaps: list = field(default_factory=list)
    meeting: object = None


def default_meeting():
    """Reunión que se muestra si no se elige una: la Junta Semanal (o la primera recurrente activa)."""
    from apps.arena_impact.models import MeetingSeries

    qs = MeetingSeries.objects.filter(is_active=True)
    return qs.filter(slug="junta-semanal").first() or qs.order_by("kind", "id").first()


def _not_applicable_departments(period, meeting) -> set:
    """Áreas con esquema en el periodo que ponderan 0 % esta reunión (sin esquema nada es «No aplica»)."""
    from apps.arena_impact.models import ImpactScheme

    scheme = ImpactScheme.objects.filter(period=period).first() if period else None
    if scheme is None or meeting is None:
        return set()
    rows: dict[int, dict] = {}
    for w in scheme.weights.all():
        rows.setdefault(w.department_id, {})[w.meeting_id] = w.weight_pct
    return {d for d, ws in rows.items() if ws.get(meeting.id, 0) <= 0 and any(v > 0 for v in ws.values())}


def _users(params, *, department_id=None, project_id=None, q="", period=None, with_outcomes=()):
    from apps.catalog.models import ProjectMembership
    from apps.core.services.arena_attendance_matching import normalize

    from apps.core.services import arena_impact_scheme

    # quien ingresó a mitad del periodo también aparece: se usa el fin del periodo, no el inicio
    users = arena_impact_scheme._people(period) if period else engine.expected_users(params)
    if with_outcomes:   # personas de baja con historial en este periodo: se muestran con su etiqueta
        from django.contrib.auth import get_user_model

        have = {u.id for u in users}
        users += list(get_user_model().objects.filter(id__in=set(with_outcomes) - have).select_related("area").order_by("full_name"))
        users.sort(key=lambda u: u.full_name)
    if department_id:
        users = [u for u in users if u.area_id and u.area.department_id == int(department_id)]
    if project_id:
        qs = ProjectMembership.objects.filter(project_id=project_id)
        if period:
            from django.db.models import Q

            qs = qs.filter(Q(start__isnull=True) | Q(start__lte=period.end_date)).filter(
                Q(end__isnull=True) | Q(end__gte=period.start_date))
        ids = set(qs.values_list("user_id", flat=True))
        users = [u for u in users if u.id in ids]
    if q:
        nq = normalize(q)
        users = [u for u in users if nq in normalize(u.full_name)]
    return users


def build(*, period, meeting=None, department_id=None, project_id=None, q="", state="", reason="") -> Matrix:
    from apps.arena_impact.models import AttendanceRecord, MeetingSession, SessionOutcome

    meeting = meeting or default_meeting()
    params, _row = ap.for_meeting(meeting, period.end_date if period else None)
    na_departments = _not_applicable_departments(period, meeting)
    sessions = list(MeetingSession.objects.filter(period=period, state="HELD", series=meeting)
                    .order_by("date", "reported_start").select_related("series")) if period and meeting else []
    with_outcomes = (SessionOutcome.objects.filter(session__in=sessions).values_list("user_id", flat=True).distinct()
                     if sessions else ())
    users = _users(params, department_id=department_id, project_id=project_id, q=q, period=period,
                   with_outcomes=with_outcomes)
    outcomes: dict[tuple, object] = {}
    if sessions:
        for o in SessionOutcome.objects.filter(session__in=sessions, user__in=users).select_related("item"):
            o.cell_style = cell_style(o)
            outcomes[(o.user_id, o.session_id)] = o
    rows = []
    for u in users:
        row = Row(user=u, not_applicable=bool(u.area_id and u.area.department_id in na_departments))
        total = Decimal(0)
        faults = Decimal(0)
        for s in sessions:
            o = outcomes.get((u.id, s.id))
            if o is None:
                continue
            row.cells[s.id] = o
            credit, counts = engine.credit_counts(o.effective_state, params)
            if counts:
                total += credit
                faults += Decimal(1) - credit
                row.counted += 1
        row.slots = [row.cells.get(s.id) for s in sessions]
        if row.counted:
            row.rate = (total / row.counted).quantize(Decimal("0.0001"))
            row.faults = faults.quantize(Decimal("0.01"))
            row.score = ap.score_from_faults(faults, params.fault_bands)
        if state and not any(c.effective_state == state for c in row.cells.values()):
            continue
        if reason and not any(c.item_id and c.item.reason == reason for c in row.cells.values()):
            continue
        rows.append(row)
    pending = {
        "names": AttendanceRecord.objects.filter(match_status__in=["UNASSIGNED", "AMBIGUOUS", "SUGGESTED"],
                                                 session__period=period).count() if period else 0,
        "sessions": MeetingSession.objects.filter(period=period, state="PENDING_REVIEW").count() if period else 0,
        "notices": _pending_notices(period),
    }
    return Matrix(period=period, sessions=sessions, rows=rows, pending=pending, params=params, meeting=meeting)


def _pending_notices(period) -> int:
    from apps.arena_impact.models import Justification, JustificationItem

    if not period:
        return 0
    n = JustificationItem.objects.filter(status="TO_CONFIRM", session__period=period).count()
    n += JustificationItem.objects.filter(status="TO_CONFIRM", session__isnull=True,
                                          justification__session_date__range=(period.start_date, period.end_date)).count()
    n += Justification.objects.filter(ai_status__in=["PENDING", "FAILED"],
                                      session_date__range=(period.start_date, period.end_date)).count()
    return n


def to_csv(matrix: Matrix) -> str:
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf, delimiter=",")
    w.writerow(["Persona", "Área"] + [s.date.strftime("%d/%m/%Y") for s in matrix.sessions]
               + ["Sesiones contadas", "Faltas", "Calificación de la reunión"])
    for r in matrix.rows:
        dept = r.user.area.department.name if r.user.area_id and r.user.area.department_id else ""
        w.writerow([r.user.full_name, dept]
                   + [STATE_LABELS.get(r.cells[s.id].effective_state, "") if s.id in r.cells else "" for s in matrix.sessions]
                   + [r.counted, r.faults if r.faults is not None else "sin datos",
                      "No aplica" if r.not_applicable else (r.score if r.score is not None else "")])
    return buf.getvalue()


# --- Ajuste manual y «Usar» ------------------------------------------------------------------

@transaction.atomic
def set_override(session, user, state: str, reason: str, actor):
    """Ajuste manual con motivo; sobrevive a los recálculos. Estado vacío = quitar el ajuste."""
    from apps.arena_impact.models import SessionOutcome

    from apps.access import services as access
    from apps.core.services import arena_impact_scheme

    if session.period_id and session.period.status == "CERRADO" and not access.has(actor, "period.closed.correct"):
        raise arena_impact_scheme.SchemeError("El periodo está cerrado; corregir una celda requiere el permiso de corrección.")
    params, row = ap.for_meeting(session.series, session.date)
    outcome, _ = SessionOutcome.objects.get_or_create(
        session=session, user=user,
        defaults=dict(state="ABSENT", counts=True, params_version=row),
    )
    outcome.override_state = state
    outcome.override_reason = reason if state else ""
    outcome.override_by = actor if state else None
    if state:
        outcome.credit, outcome.counts = engine.credit_counts(state, params)
    outcome.save()
    if session.period_id:
        engine.compute_attendance_score(user.id, session.period, params, row)
        arena_impact_scheme.recompute(session.period, user_ids=[user.id])
    return outcome


class SuggestionError(Exception):
    pass


@transaction.atomic
def apply_suggestion(user, period, actor):
    """«Usar»: escribe el score sugerido en `ArenaImpactScore` y recalcula la calificación final."""
    from apps.access import services as access
    from apps.core.services import final_flow
    from apps.evaluations.models import ArenaImpactScore

    if period.is_closed and not access.has(actor, "period.closed.correct"):
        raise SuggestionError("El periodo está cerrado; corregirlo requiere el permiso de corrección con motivo.")
    params, row = ap.current()
    score = engine.compute_attendance_score(user.id, period, params, row)
    if score.suggested_score is None:
        raise SuggestionError("Todavía no hay datos de asistencia para esta persona en el periodo.")
    note = (f"Asistencia a la Junta Semanal: {score.sessions_counted} sesión(es), tasa {score.rate:.0%}, "
            f"sugerido {score.suggested_score} (parámetros v{row.version if row else '?'}, "
            f"{timezone.localdate():%d/%m/%Y}).")
    obj, _ = ArenaImpactScore.objects.get_or_create(user=user, period=period)
    obj.score = score.suggested_score
    obj.notes = (obj.notes + "\n" if obj.notes else "") + note
    obj.captured_by = actor
    obj.save()
    final_flow.recompute_final_score(user, period)
    return obj
