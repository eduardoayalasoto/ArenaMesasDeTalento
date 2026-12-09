"""Parámetros de Impacto Arena (spec 012 §8): versionados, validados y con vista previa."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

DEFAULTS: dict = {
    "present_threshold_pct": 75,
    "absent_threshold_pct": 25,
    "partial_credit": 0.5,
    "reference": "max_presence",
    "series_window_min": 45,          # (en desuso: el horario se valida con series_tolerance_pct)
    "series_tolerance_pct": 10,
    "min_session_min": 15,
    "min_attendees": 3,
    "notice_margin_min": 10,
    "missing_sent_at": "count_unverified",
    "justified_treatment": "neutral",
    "reasons": {k: {"justifies": True, "cap": None}
                for k in ("CLIENT", "TRAINING", "PERSONAL", "HEALTH", "TIME_OFF", "OTHER")},
    "third_party_justification": "leaders_only",
    "excluded_user_ids": [],
    "score_method": "linear",
    "bands": [[0.0, 1.0], [0.5, 2.0], [0.75, 3.0], [0.9, 4.0]],
    "min_sessions": 4,
    "min_ai_confidence": 0.80,
    "purge_files_on_close": True,
    # Spec 013: calificación por reunión a partir de faltas. [[máximo de faltas, calificación], …]; el último máximo es null.
    "fault_bands": [[0, 4], [1, 3], [2, 2], [None, 1]],
}

EVENT_FAULT_BANDS = [[0, 4], [None, 1]]
# Campos que una reunión puede sobrescribir en su `rules` (el tratamiento de justificadas y los motivos son globales).
RULE_FIELDS = (
    "present_threshold_pct", "absent_threshold_pct", "partial_credit", "min_session_min", "min_attendees",
    "series_tolerance_pct", "fault_bands",
)

CHOICES = {
    "reference": {"max_presence", "session", "scheduled"},
    "missing_sent_at": {"count_unverified", "to_confirm", "reject"},
    "justified_treatment": {"neutral", "counts_as_attendance"},
    "third_party_justification": {"leaders_only", "anyone", "always_confirm"},
    "score_method": {"linear", "bands"},
}


class Params(dict):
    """Diccionario con acceso por atributo; siempre completo (rellena con los valores iniciales)."""

    def __init__(self, values: dict | None = None):
        base = copy.deepcopy(DEFAULTS)
        base.update(values or {})
        super().__init__(base)

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    @property
    def present(self) -> float:
        return float(self["present_threshold_pct"])

    @property
    def absent(self) -> float:
        return float(self["absent_threshold_pct"])


def validate(values: dict) -> Params:
    """Valida límites (spec §8). Lanza ValidationError con mensajes en español."""
    p = Params(values)
    errors = []
    for key in ("present_threshold_pct", "absent_threshold_pct"):
        if not 0 <= float(p[key]) <= 100:
            errors.append("Los umbrales deben estar entre 0 y 100.")
            break
    if float(p["absent_threshold_pct"]) >= float(p["present_threshold_pct"]):
        errors.append("El umbral de falta debe ser menor que el de presente.")
    if not 0 <= float(p["partial_credit"]) <= 1:
        errors.append("El crédito parcial debe estar entre 0 y 1.")
    for key in ("series_window_min", "min_session_min", "min_attendees", "notice_margin_min", "min_sessions"):
        if int(p[key]) < 0:
            errors.append("Los márgenes, ventanas y mínimos no pueden ser negativos.")
            break
    if not 0 <= float(p["series_tolerance_pct"]) <= 100:
        errors.append("La tolerancia del horario debe estar entre 0 y 100 %.")
    if not 0 <= float(p["min_ai_confidence"]) <= 1:
        errors.append("La confianza mínima de la IA debe estar entre 0 y 1.")
    for key, allowed in CHOICES.items():
        if p[key] not in allowed:
            errors.append(f"Valor no permitido para «{key}».")
    if p["score_method"] == "bands":
        bands = p["bands"]
        rates = [b[0] for b in bands]
        if not bands or rates != sorted(rates) or any(not 1 <= b[1] <= 4 for b in bands):
            errors.append("Las bandas deben estar ordenadas por tasa y con calificaciones de 1 a 4.")
    errors += fault_band_errors(p["fault_bands"])
    if errors:
        raise ValidationError(list(dict.fromkeys(errors)))
    return p


def fault_band_errors(bands) -> list[str]:
    """Bandas de faltas válidas: máximos crecientes, calificaciones de 1 a 4 y última banda sin tope (null)."""
    msg = "Las bandas de faltas deben tener máximos crecientes, calificaciones de 1 a 4 y la última sin tope."
    try:
        if not bands or bands[-1][0] is not None:
            return [msg]
        caps = [float(b[0]) for b in bands[:-1]]
        if caps != sorted(set(caps)) or any(c < 0 for c in caps):
            return [msg]
        if any(not 1 <= float(b[1]) <= 4 for b in bands):
            return [msg]
    except (TypeError, ValueError, IndexError):
        return [msg]
    return []


def score_from_faults(faults, bands) -> Decimal:
    """Calificación de la primera banda cuyo máximo incluye las faltas (0.5 faltas cae en «hasta 1»)."""
    f = Decimal(str(faults))
    for cap, value in bands:
        if cap is None or f <= Decimal(str(cap)):
            return Decimal(str(value)).quantize(Decimal("0.01"))
    return Decimal(str(bands[-1][1])).quantize(Decimal("0.01"))


def current_set(on: date | None = None):
    """Versión vigente de parámetros (la de mayor versión con `effective_from` ≤ fecha)."""
    from apps.arena_impact.models import ImpactParameterSet

    qs = ImpactParameterSet.objects.all()
    if on:
        qs = qs.filter(effective_from__lte=on)
    return qs.order_by("-version").first() or ImpactParameterSet.objects.order_by("-version").first()


def current(on: date | None = None) -> tuple[Params, object | None]:
    row = current_set(on)
    return (Params(row.values) if row else Params()), row


def for_meeting(meeting, on: date | None = None) -> tuple[Params, object | None]:
    """Parámetros de una reunión: los globales vigentes sobrescritos por sus `rules` (solo los campos permitidos).
    Un evento puntual toma la mayor permanencia como referencia y bandas de faltas de «todo o nada»."""
    params, row = current(on)
    if meeting is None:
        return params, row
    if getattr(meeting, "kind", "") == "EVENT":
        params["reference"] = "max_presence"
        params["fault_bands"] = copy.deepcopy(EVENT_FAULT_BANDS)
    for key, value in (meeting.rules or {}).items():
        if key in RULE_FIELDS:
            params[key] = value
    return params, row


@transaction.atomic
def create_version(values: dict, *, user, note: str = "", effective_from: date | None = None):
    """Crea una versión nueva (nunca edita las existentes)."""
    from apps.arena_impact.models import ImpactParameterSet

    params = validate(values)
    last = ImpactParameterSet.objects.order_by("-version").first()
    return ImpactParameterSet.objects.create(
        version=(last.version + 1) if last else 1, values=dict(params),
        effective_from=effective_from or date.today(), created_by=user, note=note,
    )


@dataclass
class Preview:
    cells_changed: int
    people_changed: int
    cells_total: int


def preview_impact(new_values: dict, *, periods=None) -> Preview:
    """Cuántas celdas cambiarían con los parámetros nuevos (no escribe nada)."""
    from apps.core.services import arena_attendance_engine as engine

    new = validate(new_values)
    return engine.diff_with_params(new, periods=periods)


def recompute_open_periods(*, actor=None) -> int:
    """Recalcula las sesiones de periodos no CERRADOS con la versión vigente."""
    from apps.core.services import arena_attendance_engine as engine

    return engine.recompute_all(skip_closed=True)
