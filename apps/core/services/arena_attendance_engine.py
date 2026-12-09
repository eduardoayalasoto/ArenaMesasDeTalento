"""Motor determinista de asistencia de Impacto Arena (spec 012 §7). La IA nunca decide estados."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count

from apps.core.services import arena_attendance_params as ap

S = "PRESENT", "PARTIAL", "PARTIAL_JUSTIFIED", "ABSENCE_JUSTIFIED", "ABSENT", "NOT_APPLICABLE"
PRESENT, PARTIAL, PARTIAL_J, ABSENCE_J, ABSENT, NOT_APPLICABLE = S
CDMX = None  # se resuelve perezosamente (zoneinfo)


def _tz():
    from apps.core.services.arena_attendance_parsers import CDMX as tz

    return tz


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


# --- Reconocer sesiones (§7.1) ------------------------------------------------------------

def tolerance_min(series, params) -> int:
    """Margen del horario: % de la duración programada (10 % de 60 min = 6 min), mínimo 1 minuto."""
    return max(1, round(series.scheduled_minutes * float(params.series_tolerance_pct) / 100))


def in_series(series, day: date, start: time, end: time, params) -> bool:
    """¿La sesión cae en el día y horario de la serie (hora CDMX)? Se permite anticipar el inicio o extender el
    fin hasta la tolerancia; una sesión más corta que lo programado, o que arranca tarde, sigue siendo la junta."""
    if getattr(series, "kind", "SERIES") == "EVENT":     # evento puntual: vale cualquier horario en sus fechas
        return day.isoformat() in (series.event_dates or [])
    if not series.start_time or not series.end_time:     # sin horario configurado nada cae en la serie
        return False
    if day.weekday() not in (series.weekdays or []):
        return False
    tol = tolerance_min(series, params)
    return (_minutes(start) >= _minutes(series.start_time) - tol
            and _minutes(end) <= _minutes(series.end_time) + tol
            and _minutes(start) < _minutes(series.end_time))


def reference_minutes(session, params, max_minutes: int) -> int:
    ref = params.reference
    if ref == "session":
        return session.duration_min
    if ref == "scheduled":
        return session.series.scheduled_minutes
    return min(session.duration_min, max_minutes) if max_minutes else session.duration_min


def period_for(day: date):
    from apps.catalog.models import EvaluationPeriod

    return EvaluationPeriod.objects.filter(start_date__lte=day, end_date__gte=day).first()


# --- Quién es esperado (§7.5) -----------------------------------------------------------------

def expected_users(params, day: date | None = None):
    """Quién es esperado en la junta de `day`: las personas activas y las que aún estaban en la plantilla ese día
    (baja con fecha posterior). Quien ya estaba de baja no genera faltas, pero su historial se conserva."""
    from django.db.models import Q

    excluded = set(params.excluded_user_ids or [])
    cond = Q(is_active=True)
    if day is not None:
        cond |= Q(inactive_since__gt=day)
    qs = get_user_model().objects.filter(cond).exclude(id__in=excluded)
    if day is not None:   # quien aún no había ingresado ese día no es esperado (sin fecha de ingreso: se espera siempre)
        qs = qs.filter(Q(hire_date__isnull=True) | Q(hire_date__lte=day))
    return list(qs.order_by("full_name"))


# --- Una celda (§7.3) ------------------------------------------------------------------------

@dataclass
class Cell:
    state: str
    presence_pct: Decimal
    credit: Decimal
    counts: bool
    item_id: int | None = None
    flags: dict = field(default_factory=dict)
    explanation: dict = field(default_factory=dict)


def credit_counts(state: str, params) -> tuple[Decimal, bool]:
    """Crédito y si cuenta en el denominador según el estado y el tratamiento de justificadas."""
    d = lambda v: Decimal(str(v))  # noqa: E731
    if state == PRESENT:
        return d(1), True
    if state == PARTIAL:
        return d(params.partial_credit), True
    if state in (PARTIAL_J, ABSENCE_J):
        if params.justified_treatment == "counts_as_attendance":
            return d(1), True
        return d(0), False
    if state == ABSENT:
        return d(0), True
    return d(0), False


def notice_valid(item, session, params) -> tuple[bool, dict]:
    """¿Este aviso justifica la sesión? Devuelve (válido, flags)."""
    flags: dict = {}
    if item.status != "ACCEPTED":
        return False, flags
    reason_cfg = (params.reasons or {}).get(item.reason, {"justifies": True})
    if not reason_cfg.get("justifies", True):
        return False, {"reason_not_justifying": True}
    if item.decided_by_id:  # aceptación manual: cuenta aunque sea extemporáneo
        return True, flags
    if getattr(item, "source", "") == "RULE" and item.reason == "TIME_OFF":  # day off aprobado en Odoo: no hay hora de aviso que verificar
        return True, flags
    if item.kind == "POSTERIOR":
        return False, {"late_notice": True}
    sent = item.justification.sent_at
    if sent is None:
        mode = params.missing_sent_at
        if mode == "count_unverified":
            return True, {"unverified_deadline": True}
        return False, {"unverified_deadline": True}
    start = datetime.combine(session.date, session.series.start_time or time(0, 0), tzinfo=_tz())
    limit = start.timestamp() + int(params.notice_margin_min) * 60
    if sent.timestamp() <= limit:
        return True, flags
    return False, {"late_notice": True}


def compute_cell(session, user_id: int, presence_pct: Decimal, items: list, params) -> Cell:
    present, absent = Decimal(str(params.present)), Decimal(str(params.absent))
    valid_item, flags = None, {}
    for it in items:
        ok, f = notice_valid(it, session, params)
        flags.update(f)
        if ok and valid_item is None:
            valid_item = it
            flags.update(f)
    justified = valid_item is not None
    if presence_pct >= present:
        state = PRESENT
        if justified:
            flags["unneeded_notice"] = True
    elif presence_pct >= absent:
        state = PARTIAL_J if justified else PARTIAL
    else:
        state = ABSENCE_J if justified else ABSENT
    credit, counts = credit_counts(state, params)
    return Cell(
        state=state, presence_pct=presence_pct.quantize(Decimal("0.1"), ROUND_HALF_UP), credit=credit, counts=counts,
        item_id=valid_item.id if valid_item else None, flags=flags,
        explanation={"present_threshold": float(present), "absent_threshold": float(absent),
                     "reference_min": session.reference_min},
    )


# --- Una sesión completa ----------------------------------------------------------------------

def presence_by_user(session, params) -> tuple[dict[int, Decimal], int]:
    """({user_id: % de permanencia}, referencia). Solo registros CONFIRMADOS."""
    records = list(session.records.filter(user__isnull=False, match_status="CONFIRMED"))
    minutes: dict[int, int] = {}
    for r in records:
        minutes[r.user_id] = minutes.get(r.user_id, 0) + r.minutes
    biggest = max([min(m, session.duration_min) for m in minutes.values()] or [0])
    ref = reference_minutes(session, params, biggest) or 1
    pct = {uid: min(Decimal(100), Decimal(min(m, session.duration_min)) * 100 / Decimal(ref))
           for uid, m in minutes.items()}
    return pct, ref


def compute_session_cells(session, params, users=None) -> dict[int, Cell]:
    if session.state != "HELD":
        return {}
    users = users if users is not None else expected_users(params, session.date)
    pct, ref = presence_by_user(session, params)
    session.reference_min = ref
    items_by_user: dict[int, list] = {}
    for it in session.items.select_related("justification"):
        items_by_user.setdefault(it.user_id, []).append(it)
    return {
        u.id: compute_cell(session, u.id, pct.get(u.id, Decimal(0)), items_by_user.get(u.id, []), params)
        for u in users
    }


@transaction.atomic
def recompute_session(session, params=None, params_row=None) -> int:
    """Regenera los `SessionOutcome` de la sesión sin tocar `override_*`. Devuelve celdas escritas."""
    from apps.arena_impact.models import SessionOutcome

    if params is None:
        params, params_row = ap.for_meeting(session.series, session.date)
    cells = compute_session_cells(session, params)
    if session.state == "HELD":
        session.save(update_fields=["reference_min"])
    existing = {o.user_id: o for o in session.outcomes.select_related("user")}
    to_create, to_update = [], []
    for uid, cell in cells.items():
        o = existing.pop(uid, None)
        data = dict(state=cell.state, presence_pct=cell.presence_pct, credit=cell.credit, counts=cell.counts,
                    item_id=cell.item_id, flags=cell.flags, explanation=cell.explanation, params_version=params_row)
        if o is None:
            to_create.append(SessionOutcome(session=session, user_id=uid, **data))
        else:
            for k, v in data.items():
                setattr(o, k, v)
            if o.override_state:
                o.credit, o.counts = credit_counts(o.override_state, params)
            to_update.append(o)
    SessionOutcome.objects.bulk_create(to_create)
    if to_update:
        SessionOutcome.objects.bulk_update(
            to_update, ["state", "presence_pct", "credit", "counts", "item", "flags", "explanation", "params_version"],
        )
    # quien ya no es esperado se limpia, salvo las personas dadas de baja: su historial se conserva
    stale = [o.id for o in existing.values() if not o.override_state and o.user.is_active]
    SessionOutcome.objects.filter(id__in=stale).delete()
    return len(cells)


def recompute_all(*, skip_closed: bool = True, only_period=None) -> int:
    from apps.arena_impact.models import MeetingSession

    qs = MeetingSession.objects.filter(state="HELD").select_related("series", "period")
    if only_period is not None:
        qs = qs.filter(period=only_period)
    if skip_closed:
        qs = qs.exclude(period__status="CERRADO")
    total = 0
    for s in qs:
        total += recompute_session(s)
    for period in {s.period for s in qs if s.period_id}:
        recompute_scores(period)
    return total


def diff_with_params(new_params, *, periods=None):
    """Cuántas celdas cambiarían con `new_params` (no escribe)."""
    from apps.arena_impact.models import MeetingSession, SessionOutcome

    from .arena_attendance_params import Preview

    sessions = MeetingSession.objects.filter(state="HELD").exclude(period__status="CERRADO").select_related("series")
    if periods:
        sessions = sessions.filter(period__in=periods)
    changed, people, total = 0, set(), 0
    for s in sessions:
        ref_before = s.reference_min
        cells = compute_session_cells(s, new_params)
        s.reference_min = ref_before
        stored = {o.user_id: o for o in s.outcomes.all()}
        for uid, cell in cells.items():
            total += 1
            o = stored.get(uid)
            if o is None or o.state != cell.state or o.counts != cell.counts:
                changed += 1
                people.add(uid)
    return Preview(cells_changed=changed, people_changed=len(people), cells_total=total)


# --- Tasa y score sugerido (§7.4) ----------------------------------------------------------------

def score_from_rate(rate: Decimal | None, params) -> Decimal | None:
    if rate is None:
        return None
    if params.score_method == "bands":
        score = None
        for min_rate, value in params.bands:
            if rate >= Decimal(str(min_rate)):
                score = Decimal(str(value))
        return (score or Decimal(str(params.bands[0][1]))).quantize(Decimal("0.01"))
    return (Decimal(1) + Decimal(3) * rate).quantize(Decimal("0.01"), ROUND_HALF_UP)


def compute_attendance_score(user_id: int, period, params=None, params_row=None):
    """Calcula y guarda `AttendanceScore` de la persona en el periodo."""
    from apps.arena_impact.models import AttendanceScore, SessionOutcome

    if params is None:
        params, params_row = ap.current()
    outcomes = SessionOutcome.objects.filter(user_id=user_id, session__period=period, session__state="HELD")
    total, n = Decimal(0), 0
    for o in outcomes:
        state = o.effective_state
        credit, counts = credit_counts(state, params)
        if counts:
            total += credit
            n += 1
    rate = (total / n).quantize(Decimal("0.0001")) if n else None
    obj, _ = AttendanceScore.objects.update_or_create(
        user_id=user_id, period=period,
        defaults=dict(rate=rate, suggested_score=score_from_rate(rate, params), sessions_counted=n,
                      small_sample=0 < n < int(params.min_sessions), params_version=params_row),
    )
    return obj


def recompute_scores(period) -> int:
    from apps.arena_impact.models import SessionOutcome

    params, row = ap.current()
    ids = SessionOutcome.objects.filter(session__period=period).values_list("user_id", flat=True).distinct()
    n = 0
    for uid in ids:
        compute_attendance_score(uid, period, params, row)
        n += 1
    from apps.core.services import arena_impact_scheme

    arena_impact_scheme.recompute(period)    # spec 013: único disparador del cálculo por reunión y del resultado final
    return n


__all__ = [
    "Cell", "compute_cell", "compute_session_cells", "recompute_session", "recompute_all", "diff_with_params",
    "compute_attendance_score", "recompute_scores", "score_from_rate", "expected_users", "in_series", "tolerance_min",
    "credit_counts", "period_for", "Count",
]
