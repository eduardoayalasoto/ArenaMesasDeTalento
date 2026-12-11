"""Calificación de Arena Learn (0–4) dentro de Impacto Arena (spec 014).

Criterios por semestre (`LearnCriteria`): reglas «si cumple TODAS sus condiciones → calificación N». Gana la calificación MÁS ALTA
entre las reglas cumplidas; si no se cumple ninguna, la calificación base. Cada condición mide cursos u horas concluidos
(`CourseRequest` en estado «Completado») dentro de las fechas del periodo, opcionalmente solo de un tipo, etiqueta o curso.
Para medir algo nuevo se agrega una métrica a `LearnCondition.Metric` y a `_measure`; las reglas no cambian.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q


class LearnError(ValidationError):
    """Error de negocio de los criterios con mensaje listo para mostrar."""


def _m():
    from apps.arena_impact import models as m

    return m


def completed_requests(period, user_ids):
    """Cursos concluidos (validados) en el periodo por fecha de cierre; sin cierre, por su fin tentativo."""
    from apps.learning.models import CourseRequest

    in_range = Q(closed_at__date__range=(period.start_date, period.end_date)) | Q(
        closed_at__isnull=True, end_date_planned__range=(period.start_date, period.end_date))
    return (CourseRequest.objects.filter(user_id__in=user_ids, status=CourseRequest.Status.VALIDADA).filter(in_range)
            .prefetch_related("tags"))


def _matches(req, cond) -> bool:
    if cond.kind and req.kind != cond.kind:
        return False
    if cond.course_id and req.catalog_course_id != cond.course_id:
        return False
    if cond.tag_id and cond.tag_id not in {t.id for t in req.tags.all()}:
        return False
    return True


def _measure(cond, reqs) -> Decimal:
    mine = [r for r in reqs if _matches(r, cond)]
    if cond.metric == "HOURS":
        return sum((r.duration_hours or Decimal("0") for r in mine), Decimal("0"))
    return Decimal(len(mine))


def describe(cond) -> str:
    """Frase legible de la condición: «Al menos 1 curso concluido de tipo Certificación»."""
    unit = "horas de aprendizaje" if cond.metric == "HOURS" else ("curso concluido" if cond.minimum == 1 else "cursos concluidos")
    parts = [f"Al menos {cond.minimum:g} {unit}"]
    if cond.kind:
        from apps.learning.models import CourseKind

        parts.append(f"de tipo {CourseKind(cond.kind).label}")
    if cond.tag_id:
        parts.append(f"con la etiqueta «{cond.tag.name}»")
    if cond.course_id:
        parts.append(f"del curso «{cond.course.name}»")
    return " ".join(parts)


def grade_for(criteria, reqs):
    """(calificación, explicación) de una persona con sus cursos concluidos del periodo."""
    best, met = None, None
    detail = []
    for rule in criteria.rules.all():
        results = [(c, _measure(c, reqs)) for c in rule.conditions.all()]
        ok = bool(results) and all(v >= c.minimum for c, v in results)   # una regla sin condiciones nunca se cumple
        detail.append({"grade": rule.grade, "met": ok,
                       "conditions": [{"text": describe(c), "value": float(v), "ok": v >= c.minimum} for c, v in results]})
        if ok and (best is None or rule.grade > best):
            best, met = rule.grade, rule.id
    grade = best if best is not None else criteria.base_grade
    return Decimal(grade), {"rule_id": met, "base": best is None, "rules": detail, "courses": len(reqs)}


def criteria_for(period):
    return (_m().LearnCriteria.objects.filter(period=period)
            .prefetch_related("rules__conditions__tag", "rules__conditions__course").first())


def scores_for(period, user_ids) -> dict[int, tuple[Decimal, dict]]:
    """{user_id: (calificación, explicación)}; vacío si el periodo no tiene criterios."""
    criteria = criteria_for(period)
    if criteria is None:
        return {}
    by_user = defaultdict(list)
    for r in completed_requests(period, user_ids):
        by_user[r.user_id].append(r)
    return {uid: grade_for(criteria, by_user.get(uid, [])) for uid in user_ids}


def sync_scores(period, user_ids, scores) -> None:
    """Guarda `LearnScore` de las personas calculadas y retira los de quien ya no tiene criterios."""
    m = _m()
    existing = {s.user_id: s for s in m.LearnScore.objects.filter(period=period, user_id__in=user_ids)}
    new, upd = [], []
    for uid, (grade, expl) in scores.items():
        s = existing.get(uid)
        if s is None:
            new.append(m.LearnScore(period=period, user_id=uid, score=grade, explanation=expl))
        else:
            s.score, s.explanation = grade, expl
            upd.append(s)
    m.LearnScore.objects.bulk_create(new)
    if upd:
        m.LearnScore.objects.bulk_update(upd, ["score", "explanation", "computed_at"])
    stale = set(user_ids) - set(scores)
    if stale:
        m.LearnScore.objects.filter(period=period, user_id__in=stale).delete()


# --- Mantenimiento de los criterios -------------------------------------------------------------

def _assert_editable(criteria):
    if criteria.period.status == "CERRADO":
        raise LearnError("Los criterios de un periodo cerrado son de solo lectura.")


def _recompute(period):
    from apps.core.services import arena_impact_scheme as sch

    sch.recompute(period)


@transaction.atomic
def create_criteria(period, *, user, base_grade=0, note="", copy_from_previous=True):
    """Alta de los criterios del periodo (uno por periodo); copia las reglas del periodo anterior para no partir de cero."""
    m = _m()
    if m.LearnCriteria.objects.filter(period=period).exists():
        raise LearnError("Este periodo ya tiene sus criterios de Arena Learn.")
    criteria = m.LearnCriteria.objects.create(period=period, base_grade=base_grade, note=note, created_by=user)
    prev = (m.LearnCriteria.objects.filter(period__end_date__lt=period.start_date).order_by("-period__end_date")
            .prefetch_related("rules__conditions").first()) if copy_from_previous else None
    if prev:
        for rule in prev.rules.all():
            new_rule = m.LearnRule.objects.create(criteria=criteria, grade=rule.grade)
            for c in rule.conditions.all():
                m.LearnCondition.objects.create(rule=new_rule, metric=c.metric, minimum=c.minimum, kind=c.kind,
                                                tag_id=c.tag_id, course_id=c.course_id)
        criteria.base_grade = prev.base_grade
        criteria.save(update_fields=["base_grade", "updated_at"])
    return criteria


@transaction.atomic
def update_criteria(criteria, *, base_grade, note):
    _assert_editable(criteria)
    criteria.base_grade, criteria.note = base_grade, note
    criteria.save()
    _recompute(criteria.period)


@transaction.atomic
def add_rule(criteria, *, grade):
    _assert_editable(criteria)
    return _m().LearnRule.objects.create(criteria=criteria, grade=grade)


@transaction.atomic
def remove_rule(rule):
    _assert_editable(rule.criteria)
    period = rule.criteria.period
    rule.delete()
    _recompute(period)


@transaction.atomic
def add_condition(rule, **data):
    _assert_editable(rule.criteria)
    cond = _m().LearnCondition.objects.create(rule=rule, **data)
    _recompute(rule.criteria.period)
    return cond


@transaction.atomic
def remove_condition(cond):
    _assert_editable(cond.rule.criteria)
    period = cond.rule.criteria.period
    cond.delete()
    _recompute(period)
