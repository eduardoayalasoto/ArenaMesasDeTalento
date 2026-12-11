"""Esquema de Impacto Arena por semestre (spec 013): matriz de ponderación, cálculo por reunión y resultado final.

Reglas de control:
- Las ponderaciones solo se aplican AQUÍ (al combinar). `expected_users` y `SessionOutcome` no filtran por ponderación,
  así que un periodo sin esquema nunca borra resultados: queda «Revisar: sin esquema».
- Un esquema congelado (periodo cerrado) es inmutable: `recompute` y `save_matrix` se niegan a escribirlo.
- `recompute(period)` es el único disparador del cálculo (carga, guardar esquema, editar reunión, override de celda…).
"""

from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.services import arena_attendance_engine as engine
from apps.core.services import arena_attendance_params as ap
from apps.core.services import arena_learn_scoring as learn_scoring

LEARN_NAME = "Arena Learn"

LEARN = "learn"          # clave de la columna «Arena Learn» en la matriz: (área, LEARN)
HUNDRED = Decimal("100.00")
CENT = Decimal("0.01")
Q2 = Decimal("0.01")


class SchemeError(ValidationError):
    """Error de negocio del esquema con mensaje listo para mostrar."""


# --- Esquema del periodo ----------------------------------------------------------------------

def _models():
    from apps.arena_impact import models as m

    return m


def previous_scheme(period):
    m = _models()
    return (m.ImpactScheme.objects.filter(period__end_date__lt=period.start_date)
            .exclude(period=period).order_by("-period__end_date").first())


@transaction.atomic
def ensure_scheme(period, *, user=None):
    """Esquema del periodo; si no existe se clona del anterior (o queda en borrador vacío)."""
    m = _models()
    scheme = m.ImpactScheme.objects.filter(period=period).first()
    if scheme is not None:
        return scheme
    prev = previous_scheme(period)
    scheme = m.ImpactScheme.objects.create(
        period=period, status="ACTIVE" if prev else "DRAFT", created_by=user, cloned_from=prev,
        adjust_cap=prev.adjust_cap if prev else Decimal("1.00"),
        note=f"Copiado de «{prev.period.name}»." if prev else "",
    )
    if prev:
        _copy_weights(prev, scheme)
    return scheme


def _copy_weights(src, dst) -> int:
    m = _models()
    active_meetings = set(m.MeetingSeries.objects.filter(is_active=True).values_list("id", flat=True))
    rows = [m.SchemeWeight(scheme=dst, department_id=w.department_id, meeting_id=w.meeting_id, weight_pct=w.weight_pct)
            for w in src.weights.all() if w.meeting_id in active_meetings or w.weight_pct > 0]
    m.SchemeWeight.objects.filter(scheme=dst).delete()
    m.SchemeWeight.objects.bulk_create(rows)
    m.SchemeLearnWeight.objects.filter(scheme=dst).delete()
    learn_rows = [m.SchemeLearnWeight(scheme=dst, department_id=w.department_id, weight_pct=w.weight_pct)
                  for w in src.learn_weights.all()]
    m.SchemeLearnWeight.objects.bulk_create(learn_rows)
    return len(rows) + len(learn_rows)


@transaction.atomic
def copy_from_previous(scheme, *, user=None) -> int:
    """Copia al esquema (no congelado) las ponderaciones del esquema del periodo anterior."""
    _assert_editable(scheme)
    prev = previous_scheme(scheme.period)
    if prev is None:
        raise SchemeError("No hay un esquema de un periodo anterior para copiar.")
    n = _copy_weights(prev, scheme)
    scheme.cloned_from, scheme.adjust_cap = prev, prev.adjust_cap
    scheme.note = f"Copiado de «{prev.period.name}»."
    scheme.save(update_fields=["cloned_from", "adjust_cap", "note"])
    return n


@transaction.atomic
def freeze(period) -> None:
    """Congela el esquema del periodo con una instantánea de ponderaciones, reglas y versión de parámetros."""
    m = _models()
    scheme = ensure_scheme(period)
    if scheme.status == "FROZEN":
        return
    snapshot = {
        "weights": [{"department": w.department.name, "meeting": w.meeting.name, "pct": float(w.weight_pct)}
                    for w in scheme.weights.select_related("department", "meeting")],
        "learn": [{"department": w.department.name, "pct": float(w.weight_pct)}
                  for w in scheme.learn_weights.select_related("department")],
        "meetings": {mt.name: {"kind": mt.kind, "rules": mt.rules} for mt in m.MeetingSeries.objects.all()},
        "params_version": getattr(ap.current(period.end_date)[1], "version", None),
        "adjust_cap": float(scheme.adjust_cap),
    }
    scheme.status, scheme.frozen_snapshot = "FROZEN", snapshot
    scheme.save(update_fields=["status", "frozen_snapshot", "updated_at"])


def _assert_editable(scheme):
    if scheme.status == "FROZEN" or scheme.period.status == "CERRADO":
        raise SchemeError("El esquema de un periodo cerrado es de solo lectura.")


def departments():
    from apps.catalog.models import Department

    return list(Department.objects.filter(is_active=True).order_by("order", "name"))


def matrix_meetings(scheme):
    """Reuniones activas y las inactivas que aún tienen ponderación mayor a 0 en este esquema."""
    m = _models()
    heavy = set(scheme.weights.filter(weight_pct__gt=0).values_list("meeting_id", flat=True))
    return list(m.MeetingSeries.objects.filter(Q(is_active=True) | Q(id__in=heavy)).order_by("-is_active", "name"))


def weights_by_dept(scheme) -> dict[int, dict[int, Decimal]]:
    out: dict[int, dict[int, Decimal]] = defaultdict(dict)
    for w in scheme.weights.all():
        out[w.department_id][w.meeting_id] = w.weight_pct
    return out


def learn_by_dept(scheme) -> dict[int, Decimal]:
    return {w.department_id: w.weight_pct for w in scheme.learn_weights.all()}


def build_matrix(scheme):
    """Filas (área) × columnas (reunión + Arena Learn) con las ponderaciones guardadas; lo no guardado va en 0."""
    meetings = matrix_meetings(scheme)
    saved, learn = weights_by_dept(scheme), learn_by_dept(scheme)
    rows = []
    for d in departments():
        vals = [saved.get(d.id, {}).get(mt.id, Decimal("0.00")) for mt in meetings]
        learn_val = learn.get(d.id, Decimal("0.00"))
        total = sum(vals, learn_val)
        rows.append({"department": d, "values": list(zip(meetings, vals)), "learn": learn_val, "total": total,
                     "ok": total == HUNDRED, "residual": HUNDRED - total})
    return meetings, rows


def parse_amount(raw) -> Decimal:
    try:
        v = Decimal(str(raw).strip().replace(",", ".") or "0")
    except Exception as exc:  # noqa: BLE001
        raise SchemeError("Cada ponderación debe ser un número.") from exc
    if v < 0 or v > 100:
        raise SchemeError("Cada ponderación debe estar entre 0 y 100.")
    return v.quantize(Q2, ROUND_HALF_UP)


def validate_values(values: dict[tuple[int, int], Decimal], depts, meetings) -> dict[int, str]:
    """Errores por área (id): cada fila debe sumar exactamente 100.00."""
    errors = {}
    for d in depts:
        total = sum((values.get((d.id, mt.id), Decimal("0")) for mt in meetings), values.get((d.id, LEARN), Decimal("0")))
        if total != HUNDRED:
            diff = HUNDRED - total
            sign = "faltan" if diff > 0 else "sobran"
            errors[d.id] = f"Suma {total:.2f} %: {sign} {abs(diff):.2f} para llegar a 100 %."
    return errors


@transaction.atomic
def save_matrix(scheme, values: dict[tuple[int, int], Decimal], *, user=None, note: str | None = None) -> dict:
    """Valida 100 % por área en servidor y guarda. Recalcula el periodo si ya tenía resultados.
    Devuelve {'saved': n, 'errors': {dept_id: msg}}; con errores no escribe nada."""
    m = _models()
    scheme = m.ImpactScheme.objects.select_for_update().select_related("period").get(pk=scheme.pk)
    _assert_editable(scheme)
    depts, meetings = departments(), matrix_meetings(scheme)
    errors = validate_values(values, depts, meetings)
    if errors:
        return {"saved": 0, "errors": errors}
    existing = {(w.department_id, w.meeting_id): w for w in scheme.weights.all()}
    to_create, to_update = [], []
    for d in depts:
        for mt in meetings:
            val = values.get((d.id, mt.id), Decimal("0.00"))
            w = existing.get((d.id, mt.id))
            if w is None:
                to_create.append(m.SchemeWeight(scheme=scheme, department=d, meeting=mt, weight_pct=val))
            elif w.weight_pct != val:
                w.weight_pct = val
                to_update.append(w)
    m.SchemeWeight.objects.bulk_create(to_create)
    for w in to_update:           # una a una para dejar bitácora (simple_history)
        w.save()
    learn_existing = {w.department_id: w for w in scheme.learn_weights.all()}
    learn_changed = 0
    for d in depts:
        val = values.get((d.id, LEARN), Decimal("0.00"))
        w = learn_existing.get(d.id)
        if w is None:
            m.SchemeLearnWeight.objects.create(scheme=scheme, department=d, weight_pct=val)
            learn_changed += 1
        elif w.weight_pct != val:
            w.weight_pct = val
            w.save()
            learn_changed += 1
    scheme.status = "ACTIVE"
    if note is not None:
        scheme.note = note
    if user is not None:
        scheme.created_by = scheme.created_by or user
    scheme.save()
    recompute(scheme.period)
    return {"saved": len(to_create) + len(to_update) + learn_changed, "errors": {}}


def affected_counts(period) -> dict:
    """Cuántas calificaciones y sesiones existen ya en el periodo (para pedir confirmación antes de cambiar el esquema)."""
    m = _models()
    return {"results": m.ImpactResult.objects.filter(period=period).count(),
            "published": m.ImpactResult.objects.filter(period=period, published_score__isnull=False).count()}


def preview(scheme, values: dict[tuple[int, int], Decimal], limit: int = 8) -> list[dict]:
    """Calificación de personas de ejemplo con las ponderaciones propuestas (no guarda nada)."""
    m = _models()
    rows = []
    results = (m.ImpactResult.objects.filter(period=scheme.period, department__isnull=False)
               .select_related("user", "department").order_by("department_id", "user__full_name"))
    seen: dict[int, int] = defaultdict(int)
    learn = dict(m.LearnScore.objects.filter(period=scheme.period).values_list("user_id", "score"))
    scores: dict[int, dict[int, m.MeetingScore]] = defaultdict(dict)
    for ms in m.MeetingScore.objects.filter(period=scheme.period, status="OK"):
        scores[ms.user_id][ms.meeting_id] = ms
    for r in results:
        if seen[r.department_id] >= 2 or len(rows) >= limit:
            continue
        seen[r.department_id] += 1
        parts = [(values.get((r.department_id, mid), Decimal("0")), ms.score) for mid, ms in scores[r.user_id].items()]
        if r.user_id in learn:
            parts.append((values.get((r.department_id, LEARN), Decimal("0")), learn[r.user_id]))
        proposed = combine(parts)
        rows.append({"user": r.user, "department": r.department, "current": r.calculated, "proposed": proposed})
    return rows


# --- Cálculo ----------------------------------------------------------------------------------

def combine(parts) -> Decimal | None:
    """Promedio ponderado `Σ(w·s)/Σ(w)` sobre las reuniones con ponderación > 0 y calificación; None si no hay."""
    num = den = Decimal("0")
    for weight, score in parts:
        if weight and weight > 0 and score is not None:
            num += Decimal(weight) * Decimal(score)
            den += Decimal(weight)
    if den == 0:
        return None
    return (num / den).quantize(Q2, ROUND_HALF_UP)


def apply_adjustments(calculated, adjustments) -> Decimal | None:
    """Resultado final: aplica los ajustes en orden (un fijo reemplaza; los delta suman) y limita a 1–4.
    Un ajuste que revierte a otro anula a ambos."""
    reverted = {a.reverts_id for a in adjustments if a.reverts_id}
    final = calculated
    for a in adjustments:
        if a.reverts_id or a.id in reverted:
            continue
        if a.mode == "FIXED":
            final = Decimal(a.value)
        elif final is not None:
            final = final + Decimal(a.value)
    if final is None:
        return None
    return min(Decimal("4.00"), max(Decimal("1.00"), final)).quantize(Q2, ROUND_HALF_UP)


def _people(period):
    """Personas que cuentan en el periodo: activas o dadas de baja dentro/después de él, ya ingresadas."""
    excluded = set(ap.current(period.end_date)[0].excluded_user_ids or [])
    cond = Q(is_active=True) | Q(inactive_since__gte=period.start_date)
    qs = (get_user_model().objects.filter(cond)
          .filter(Q(hire_date__isnull=True) | Q(hire_date__lte=period.end_date))
          .exclude(id__in=excluded).select_related("area__department"))
    return list(qs)


def meeting_scores(period, meetings, user_ids=None) -> dict[tuple[int, int], dict]:
    """{(meeting_id, user_id): {score, faults, counted}} a partir de los resultados de celda del periodo."""
    m = _models()
    qs = m.SessionOutcome.objects.filter(session__period=period, session__state="HELD").select_related("session")
    if user_ids is not None:
        qs = qs.filter(user_id__in=user_ids)
    by_meeting = {mt.id: ap.for_meeting(mt, period.end_date)[0] for mt in meetings}
    acc: dict[tuple[int, int], dict] = {}
    for o in qs:
        mid = o.session.series_id
        params = by_meeting.get(mid)
        if params is None:
            continue
        credit, counts = engine.credit_counts(o.effective_state, params)
        if not counts:
            continue
        cell = acc.setdefault((mid, o.user_id), {"faults": Decimal("0"), "counted": 0, "absent": 0})
        cell["counted"] += 1
        cell["faults"] += Decimal(1) - credit
        cell["absent"] += 1 if o.effective_state == "ABSENT" else 0
    for (mid, _uid), cell in acc.items():
        cell["score"] = ap.score_from_faults(cell["faults"], by_meeting[mid].fault_bands)
    return acc


@transaction.atomic
def recompute(period, *, user_ids=None) -> int:
    """Recalcula `MeetingScore` e `ImpactResult` del periodo. Devuelve cuántos resultados escribió.
    No toca periodos congelados. Sin esquema: todas las personas quedan «Revisar: sin esquema»."""
    m = _models()
    scheme = m.ImpactScheme.objects.filter(period=period).first()
    if (scheme is not None and scheme.status == "FROZEN") or period.status == "CERRADO":
        return 0
    people = _people(period)
    if user_ids is not None:
        wanted = set(user_ids)
        people = [u for u in people if u.id in wanted]
    ids = [u.id for u in people]
    meetings = list(m.MeetingSeries.objects.filter(is_active=True))
    heavy_ids = set()
    weights: dict[int, dict[int, Decimal]] = defaultdict(dict)
    if scheme is not None:
        weights = weights_by_dept(scheme)
        heavy_ids = {mid for row in weights.values() for mid, w in row.items() if w > 0}
        have = {mt.id for mt in meetings}
        meetings += list(m.MeetingSeries.objects.filter(id__in=heavy_ids - have))
    acc = meeting_scores(period, meetings, ids)
    params_row = ap.current(period.end_date)[1]
    learn_w = learn_by_dept(scheme) if scheme is not None else {}
    learn_scores = learn_scoring.scores_for(period, ids)
    learn_scoring.sync_scores(period, ids, learn_scores)

    existing_ms = {(x.meeting_id, x.user_id): x
                   for x in m.MeetingScore.objects.filter(period=period, user_id__in=ids)}
    existing_res = {r.user_id: r for r in m.ImpactResult.objects.filter(period=period, user_id__in=ids)
                    .prefetch_related("adjustments")}
    ms_new, ms_upd, keep_ms = [], [], set()
    res_new, res_upd = [], []
    for u in people:
        dept = u.area.department if u.area_id and u.area.department_id else None
        row = weights.get(dept.id, {}) if dept else {}
        learn_pct = learn_w.get(dept.id, Decimal("0")) if dept else Decimal("0")
        reasons = []
        if scheme is None:
            reasons.append("sin_esquema")
        elif dept is None:
            reasons.append("sin_area")
        elif not any(w > 0 for w in row.values()) and learn_pct <= 0:
            reasons.append("sin_esquema")
        if not u.is_active or (u.inactive_since and u.inactive_since <= period.end_date):
            reasons.append("baja")
        parts, breakdown = [], []
        for mt in meetings:
            w = row.get(mt.id, Decimal("0"))
            if w <= 0:
                continue
            data = acc.get((mt.id, u.id))
            status = "OK" if data else "NO_DATA"
            score = data["score"] if data else None
            keep_ms.add((mt.id, u.id))
            payload = dict(score=score, status=status, faults=data["faults"] if data else Decimal("0"),
                           sessions_counted=data["counted"] if data else 0, params_version=params_row,
                           explanation={"weight": float(w), "absences": data["absent"] if data else 0})
            ms = existing_ms.get((mt.id, u.id))
            if ms is None:
                ms_new.append(m.MeetingScore(period=period, meeting=mt, user=u, **payload))
            else:
                for k, v in payload.items():
                    setattr(ms, k, v)
                ms_upd.append(ms)
            parts.append((w, score))
            breakdown.append({"meeting_id": mt.id, "meeting": mt.name, "weight": float(w),
                              "score": float(score) if score is not None else None,
                              "faults": float(data["faults"]) if data else None,
                              "counted": data["counted"] if data else 0})
        if learn_pct > 0:
            learn_grade = learn_scores.get(u.id, (None, {}))[0]
            parts.append((learn_pct, learn_grade))
            breakdown.append({"meeting_id": None, "meeting": LEARN_NAME, "weight": float(learn_pct),
                              "score": float(learn_grade) if learn_grade is not None else None,
                              "faults": None, "counted": 0})
        calculated = combine(parts)
        if calculated is None and "sin_esquema" not in reasons and "sin_area" not in reasons:
            reasons.append("sin_datos")
        prev = existing_res.get(u.id)
        if prev and prev.department_id and dept and prev.department_id != dept.id:
            reasons.append("cambio_de_area")
        adjustments = list(prev.adjustments.all()) if prev else []
        final = apply_adjustments(calculated, adjustments)
        reviewed_by, reviewed_at = (prev.reviewed_by_id, prev.reviewed_at) if prev else (None, None)
        if prev and sorted(prev.review_reasons or []) != sorted(reasons):
            reviewed_by, reviewed_at = None, None       # el motivo cambió: hay que volver a revisar
        if reasons and reviewed_at is None:
            status = "NO_DATA" if reasons == ["sin_datos"] else "REVIEW"
        else:
            status = "OK"
        data = dict(department=dept, calculated=calculated, final_score=final, status=status,
                    review_reasons=reasons, reviewed_by_id=reviewed_by, reviewed_at=reviewed_at,
                    breakdown={"meetings": breakdown})
        if prev is None:
            res_new.append(m.ImpactResult(period=period, user=u, **data))
        else:
            if prev.status == "LEGACY":
                continue
            for k, v in data.items():
                setattr(prev, k, v)
            res_upd.append(prev)
    m.MeetingScore.objects.bulk_create(ms_new)
    if ms_upd:
        m.MeetingScore.objects.bulk_update(
            ms_upd, ["score", "status", "faults", "sessions_counted", "params_version", "explanation", "computed_at"])
    m.ImpactResult.objects.bulk_create(res_new)
    if res_upd:
        m.ImpactResult.objects.bulk_update(
            res_upd, ["department", "calculated", "final_score", "status", "review_reasons", "reviewed_by",
                      "reviewed_at", "breakdown", "computed_at"])
    stale_keys = [k for k in existing_ms if k not in keep_ms]
    if stale_keys:
        m.MeetingScore.objects.filter(
            period=period, id__in=[existing_ms[k].id for k in stale_keys]).delete()
    return len(res_new) + len(res_upd)


# --- Ajustes, revisión y publicación ----------------------------------------------------------

def _require_open(period, actor, reason):
    from apps.access import services as access

    if period.status == "CERRADO":
        if actor is None or not access.has(actor, "period.closed.correct"):
            raise SchemeError("El periodo está cerrado; corregirlo requiere el permiso de corrección.")
        if not (reason or "").strip():
            raise SchemeError("En un periodo cerrado debes capturar un motivo.")


@transaction.atomic
def add_adjustment(result, *, mode: str, value, reason: str, actor):
    """Agrega un ajuste (delta o valor fijo) con motivo; el acumulado respeta el tope y el rango 1–4."""
    m = _models()
    result = m.ImpactResult.objects.select_for_update().select_related("period").get(pk=result.pk)
    _require_open(result.period, actor, reason)
    if not (reason or "").strip():
        raise SchemeError("El motivo del ajuste es obligatorio.")
    if mode not in ("DELTA", "FIXED"):
        raise SchemeError("Tipo de ajuste no válido.")
    value = Decimal(str(value)).quantize(Q2, ROUND_HALF_UP)
    if result.status == "LEGACY":
        raise SchemeError("Los resultados históricos no se ajustan.")
    if mode == "FIXED" and not Decimal("1") <= value <= Decimal("4"):
        raise SchemeError("El valor fijo debe estar entre 1 y 4.")
    if mode == "DELTA" and result.calculated is None:
        raise SchemeError("Esta persona no tiene calificación calculada: usa un valor fijo.")
    scheme = m.ImpactScheme.objects.filter(period=result.period).first()
    cap = scheme.adjust_cap if scheme else Decimal("1.00")
    adj = m.ImpactAdjustment(result=result, mode=mode, value=value, reason=reason.strip(), actor=actor)
    final = apply_adjustments(result.calculated, [*result.adjustments.all(), _AdjProxy(adj)])
    if final is None:
        raise SchemeError("El ajuste no produce una calificación válida.")
    raw = _unclamped(result.calculated, [*result.adjustments.all(), _AdjProxy(adj)])
    if not Decimal("1") <= raw <= Decimal("4"):
        raise SchemeError("La calificación resultante debe quedar entre 1 y 4.")
    if result.calculated is not None and abs(final - result.calculated) > cap:
        raise SchemeError(f"El ajuste acumulado no puede superar ±{cap} sobre la calculada ({result.calculated}).")
    adj.save()
    result.final_score = final
    if result.calculated is None:
        result.status, result.review_reasons = "REVIEW", sorted(set(result.review_reasons or []) | {"sin_datos"})
    result.save()
    return adj


class _AdjProxy:
    """Ajuste aún no guardado, con la misma interfaz que `ImpactAdjustment` para validarlo antes de escribirlo."""

    id = None
    reverts_id = None

    def __init__(self, adj):
        self.mode, self.value = adj.mode, adj.value


def _unclamped(calculated, adjustments) -> Decimal:
    final = calculated
    reverted = {a.reverts_id for a in adjustments if a.reverts_id}
    for a in adjustments:
        if a.reverts_id or a.id in reverted:
            continue
        if a.mode == "FIXED":
            final = Decimal(a.value)
        elif final is not None:
            final = final + Decimal(a.value)
    return final if final is not None else Decimal("0")


@transaction.atomic
def revert_adjustment(adjustment, *, actor, reason: str):
    """Deshace un ajuste agregando otro que lo revierte (la bitácora nunca se edita)."""
    m = _models()
    result = m.ImpactResult.objects.select_for_update().select_related("period").get(pk=adjustment.result_id)
    _require_open(result.period, actor, reason)
    if not (reason or "").strip():
        raise SchemeError("El motivo es obligatorio.")
    if adjustment.reverts_id or hasattr(adjustment, "reverted_by"):
        raise SchemeError("Ese ajuste ya está revertido.")
    inverse = m.ImpactAdjustment.objects.create(result=result, mode=adjustment.mode, value=0,
                                                reason=reason.strip(), actor=actor, reverts=adjustment)
    result.final_score = apply_adjustments(result.calculated, list(result.adjustments.all()))
    result.save()
    return inverse


@transaction.atomic
def mark_reviewed(result, *, actor):
    result.reviewed_by, result.reviewed_at = actor, timezone.now()
    result.status = "OK"
    result.save(update_fields=["reviewed_by", "reviewed_at", "status"])
    return result


def publish_preview(period) -> list:
    """Filas que se publicarían: personas con calificación final distinta de la publicada."""
    m = _models()
    from apps.evaluations.models import ArenaImpactScore

    current = {a.user_id: a.score for a in ArenaImpactScore.objects.filter(period=period)}
    rows = []
    for r in (m.ImpactResult.objects.filter(period=period).exclude(status="LEGACY").select_related("user", "department")
              .order_by("user__full_name")):
        if r.final_score is None:
            continue
        if current.get(r.user_id) == r.final_score and r.published_score == r.final_score:
            continue
        rows.append({"result": r, "current": current.get(r.user_id), "needs_review": r.status in ("REVIEW", "NO_DATA")})
    return rows


AUTO_OPEN, AUTO_CLOSE = "[IA-auto]", "[/IA-auto]"


def _auto_note(result) -> str:
    parts = [f"{b['meeting']} {b['score']:.2f} ({b['weight']:g} %)" for b in result.breakdown.get("meetings", [])
             if b.get("score") is not None]
    extra = f" Ajuste manual aplicado: {result.final_score}." if result.final_score != result.calculated else ""
    return f"{AUTO_OPEN}Impacto Arena {result.period.name}: {'; '.join(parts) or 'sin datos'}.{extra}{AUTO_CLOSE}"


def publish(period, *, actor, user_ids=None, include_review: bool = False, reason: str = "") -> dict:
    """Publica la calificación final a `ArenaImpactScore` (idempotente y atómica por persona)."""
    from apps.core.services import final_flow
    from apps.evaluations.models import ArenaImpactScore

    _require_open(period, actor, reason)
    m = _models()
    ok, failed, skipped = [], [], []
    qs = m.ImpactResult.objects.filter(period=period, final_score__isnull=False).exclude(status="LEGACY").select_related("user", "period")
    if user_ids is not None:
        qs = qs.filter(user_id__in=user_ids)
    for r in qs:
        if r.status in ("REVIEW", "NO_DATA") and not include_review:
            skipped.append(r.user_id)
            continue
        try:
            with transaction.atomic():
                obj, _ = ArenaImpactScore.objects.select_for_update().get_or_create(user=r.user, period=period)
                notes = obj.notes or ""
                if AUTO_OPEN in notes and AUTO_CLOSE in notes:
                    head, rest = notes.split(AUTO_OPEN, 1)
                    tail = rest.split(AUTO_CLOSE, 1)[1]
                    notes = (head + _auto_note(r) + tail).strip()
                else:
                    notes = (notes + "\n" if notes else "") + _auto_note(r)
                obj.score, obj.notes, obj.captured_by = r.final_score, notes, actor
                if reason.strip() and period.status == "CERRADO":
                    obj._change_reason = reason.strip()
                obj.save()
                r.published_score, r.published_at, r.published_by = r.final_score, timezone.now(), actor
                r.save(update_fields=["published_score", "published_at", "published_by"])
                final_flow.recompute_final_score(r.user, period)
            ok.append(r.user_id)
        except Exception:  # noqa: BLE001 — una falla no frena a las demás; se reporta
            failed.append(r.user_id)
    return {"published": len(ok), "failed": failed, "skipped": len(skipped)}
