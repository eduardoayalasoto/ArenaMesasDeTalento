"""Revisión humana de lo dudoso (spec 012 §9): nombres, avisos y sesiones. Todo lo confirmado se recuerda."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.core.services import arena_attendance_engine as engine
from apps.core.services import arena_attendance_matching as matching


def pending_names(period=None):
    from apps.arena_impact.models import AttendanceRecord

    qs = AttendanceRecord.objects.filter(match_status__in=["UNASSIGNED", "AMBIGUOUS", "SUGGESTED"]) \
        .select_related("session", "user").order_by("-session__date", "raw_name")
    return qs.filter(session__period=period) if period else qs


def pending_sessions():
    from apps.arena_impact.models import MeetingSession

    return MeetingSession.objects.filter(state="PENDING_REVIEW").order_by("-date")


def out_of_series_sessions():
    """Informativo: no cuentan ni se consideran pendientes; se pueden reclasificar si de verdad fueron la junta."""
    from apps.arena_impact.models import MeetingSession

    return MeetingSession.objects.filter(state="OUT_OF_SERIES").order_by("-date", "reported_start")


def pending_items():
    from apps.arena_impact.models import JustificationItem

    return JustificationItem.objects.filter(status__in=["TO_CONFIRM", "LATE_NOTICE"]) \
        .select_related("user", "session", "justification", "justification__author_user").order_by("-justification__session_date")


def pending_justifications():
    from apps.arena_impact.models import Justification

    return Justification.objects.filter(ai_status__in=["PENDING", "FAILED"]).order_by("-session_date")


@transaction.atomic
def assign_name(record, user, actor, *, save_alias: bool = True):
    """Confirma (o corrige) a quién corresponde un nombre del reporte; lo recuerda como alias."""
    from apps.arena_impact.models import AttendanceRecord, PersonAlias

    record.user, record.match_status = user, "CONFIRMED"
    record.save(update_fields=["user", "match_status"])
    if save_alias and record.normalized_name:
        PersonAlias.objects.update_or_create(
            alias_normalized=record.normalized_name, defaults={"user": user, "confirmed_by": actor},
        )
        # el mismo nombre en otras sesiones pendientes queda resuelto de una vez
        for other in AttendanceRecord.objects.filter(normalized_name=record.normalized_name).exclude(
                match_status="CONFIRMED").exclude(pk=record.pk).select_related("session"):
            other.user, other.match_status = user, "CONFIRMED"
            other.save(update_fields=["user", "match_status"])
            engine.recompute_session(other.session)
    engine.recompute_session(record.session)
    _rescore(record.session)


@transaction.atomic
def mark_external(record, actor):
    record.user, record.match_status = None, "EXTERNAL"
    record.is_external = True
    record.save(update_fields=["user", "match_status", "is_external"])
    engine.recompute_session(record.session)


@transaction.atomic
def decide_item(item, decision: str, actor, note: str = ""):
    """Acepta o rechaza un aviso. Aceptar un extemporáneo cuenta (decisión humana con quién y cuándo)."""
    item.status = "ACCEPTED" if decision == "accept" else "REJECTED"
    item.decided_by, item.decided_at = actor, timezone.now()
    if note:
        item.note = note
    item.source = "MANUAL" if item.source == "AI" and decision == "accept" else item.source
    item.save()
    if item.session_id:
        engine.recompute_session(item.session)
        _rescore(item.session)
    return item


def save_notice_decisions(decisions: dict, actor) -> tuple[int, int]:
    """Aplica {id de aviso: 'accept'|'reject'} solo a los avisos que siguen pendientes. Devuelve (aceptados, rechazados)."""
    items = {i.pk: i for i in pending_items().filter(pk__in=list(decisions))}
    accepted = rejected = 0
    for pk, decision in decisions.items():
        item = items.get(pk)
        if item is None:
            continue
        decide_item(item, decision, actor)
        accepted += decision == "accept"
        rejected += decision == "reject"
    return accepted, rejected


@transaction.atomic
def set_session_state(session, state: str, actor, note: str = ""):
    session.state = state
    if note:
        session.notes = (session.notes + "\n" if session.notes else "") + note
    session.save()
    engine.recompute_session(session)
    _rescore(session)
    return session


@transaction.atomic
def add_manual_notice(*, user, session, kind: str, reason: str, actor, note: str = ""):
    """Captura manual de un aviso (cuando no hay IA o no interpretó): cuenta como aceptado."""
    import hashlib

    from apps.arena_impact.models import Justification, JustificationItem

    digest = hashlib.sha256(f"manual|{user.pk}|{session.pk}|{kind}|{timezone.now().isoformat()}".encode()).hexdigest()
    j = Justification.objects.create(
        batch=None, period=session.period, row_hash=digest, session_date=session.date, author_raw=actor.full_name, author_user=actor,
        covers_raw=user.full_name, kind_raw=kind, reason_raw=reason, ai_status="MANUAL", original_text=note,
    )
    item = JustificationItem.objects.create(
        justification=j, user=user, session=session, kind=kind, reason=reason, via="PERSON", confidence=1,
        status="ACCEPTED", source="MANUAL", decided_by=actor, decided_at=timezone.now(), note=note,
    )
    engine.recompute_session(session)
    _rescore(session)
    return item


def _rescore(session):
    if session.period_id:
        engine.recompute_scores(session.period)


__all__ = ["assign_name", "mark_external", "decide_item", "set_session_state", "add_manual_notice",
           "pending_names", "pending_sessions", "out_of_series_sessions", "save_notice_decisions", "pending_items", "pending_justifications", "matching"]
