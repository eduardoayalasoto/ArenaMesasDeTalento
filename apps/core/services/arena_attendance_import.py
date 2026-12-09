"""Orquestación de cargas de Impacto Arena (spec 012): validar, crear lote, procesar por lotes.

Cada llamada a `process_chunk` avanza un lote y es segura de repetir (idempotente por huella y claves únicas).
"""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from apps.core.services import arena_attendance_engine as engine
from apps.core.services import arena_attendance_matching as matching
from apps.core.services import arena_attendance_params as ap
from apps.core.services.arena_attendance_parsers import ParseResult, detect_and_parse

log = logging.getLogger(__name__)

SESSIONS_PER_CHUNK = 3
AI_ROWS_PER_CHUNK = 25
MAX_FILE_BYTES = 1_000_000


class UploadError(Exception):
    """Error de carga con mensaje listo para mostrar."""


def read_upload(uploaded) -> str:
    if uploaded.size > MAX_FILE_BYTES:
        raise UploadError(f"«{uploaded.name}» pesa más de 1 MB.")
    name = uploaded.name.lower()
    if name.endswith(".xlsx"):
        from apps.core.services import arena_attendance_timeoff as timeoff

        try:
            return timeoff.xlsx_to_text(uploaded.read())
        except timeoff.TimeOffFormatError as exc:
            raise UploadError(f"«{uploaded.name}»: {exc}") from exc
    if not name.endswith(".md"):
        raise UploadError(f"«{uploaded.name}» no es un archivo .md (Claude) ni .xlsx (vacaciones de Odoo).")
    raw = uploaded.read()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UploadError(f"«{uploaded.name}» no está en UTF-8.") from exc


def validate_files(texts: list[tuple[str, str]], series) -> list[dict]:
    """Reporte previo por archivo (no guarda nada). `texts` = [(nombre, contenido)]."""
    from apps.arena_impact.models import ImportBatch

    report = []
    for name, text in texts:
        res = detect_and_parse(text)
        _check_meeting_key(res, series)
        already = ImportBatch.objects.filter(series=series, kind=res.kind, sha256=res.sha256).exists() if res.kind else False
        warnings = list(res.warnings)
        for d, start, end, dur in res.sessions:
            if not engine.in_series(series, d, start, end, ap.for_meeting(series, d)[0]):
                warnings.append(
                    f"La sesión del {d:%d/%m/%Y} {start:%H:%M} queda fuera de la serie (no contará salvo que la reclasifiques)."
                )
        warnings += _overlap_notes(res, series)
        if res.chat and series.attendance_chat and res.kind == "ATTENDANCE" and \
                matching.normalize(res.chat) != matching.normalize(series.attendance_chat):
            warnings.append(f"El chat del archivo («{res.chat}») no coincide con el de la serie.")
        report.append({"name": name, "result": res, "already": already, "warnings": warnings, "text": text})
    return report


def _check_meeting_key(res, series) -> None:
    """El encabezado del archivo debe nombrar la reunión elegida (spec 013). Sin clave: aviso y se asigna a la elegida.
    Las vacaciones de Odoo no son de una reunión: aplican a todas."""
    from apps.arena_impact.models import MeetingSeries

    if res.kind not in ("ATTENDANCE", "JUSTIFICATIONS") or res.errors:
        return
    key = (res.header.get("clave") or "").strip().lower()
    if not key:
        res.warnings.append("El archivo no trae «Clave» de reunión (es de la versión anterior del prompt): "
                            f"se asigna a «{series.name}».")
        return
    if key != series.slug:
        other = MeetingSeries.objects.filter(slug=key).first()
        theirs = other.name if other else (res.header.get("reunión") or key)
        res.errors.append((1, f"Este archivo es de la reunión «{theirs}»; elegiste «{series.name}». "
                              "No se guardó nada: elige la reunión correcta."))
        return
    if res.chat and series.attendance_chat and res.kind == "ATTENDANCE" and \
            matching.normalize(res.chat) != matching.normalize(series.attendance_chat):
        pass  # el aviso de chat distinto ya lo agrega validate_files


def scoped_hash(series, digest: str) -> str:
    """Huella del aviso con la reunión: el mismo aviso en dos reuniones el mismo día no se deduplica entre ellas.
    La reunión histórica (`junta-semanal`) conserva sus huellas anteriores."""
    import hashlib

    if series.slug == "junta-semanal":
        return digest
    return hashlib.sha256(f"{series.slug}|{digest}".encode()).hexdigest()


def _overlap_notes(res, series) -> list[str]:
    """Avisa (sin bloquear) cuando un archivo nuevo se traslapa con lo ya cargado: se actualiza, nunca se duplica."""
    from apps.arena_impact.models import Justification, MeetingSession

    notes = []
    if res.kind == "ATTENDANCE" and res.ok:
        keys = {(d, s) for d, s, _e, _u in res.sessions}
        known = MeetingSession.objects.filter(series=series, date__in={k[0] for k in keys})
        n = sum(1 for s in known if (s.date, s.reported_start) in keys)
        if n:
            notes.append(f"{n} de sus {len(keys)} sesión(es) ya estaban cargadas: se actualizan sin duplicarse "
                         "y se conservan tus asignaciones y decisiones.")
    elif res.kind == "JUSTIFICATIONS" and res.ok:
        n = Justification.objects.filter(row_hash__in=[scoped_hash(series, r.row_hash) for r in res.justifications]).count()
        if n:
            notes.append(f"{n} de sus {len(res.justifications)} aviso(s) ya estaban cargados: se omiten, no se duplican.")
    elif res.kind == "TIME_OFF" and res.ok:
        notes.append("Si una vacación ya se había cruzado en otra carga, no se vuelve a registrar.")
    return notes


@transaction.atomic
def create_batch(res: ParseResult, text: str, series, user):
    """Crea el lote (o devuelve el existente si la huella ya se cargó)."""
    from apps.arena_impact.models import ImportBatch

    existing = ImportBatch.objects.filter(series=series, kind=res.kind, sha256=res.sha256).first()
    if existing:
        return existing, False
    header = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in res.header.items()}
    header.update(chat=res.chat, notes=res.notes)
    batch = ImportBatch.objects.create(
        series=series, kind=res.kind, sha256=res.sha256, content=text, header=header, uploaded_by=user,
        status="VALIDATED",
        stats={"warnings": res.warnings,
               "total": len(res.sessions) if res.kind == "ATTENDANCE" else (
                   len(res.leaves) if res.kind == "TIME_OFF" else len(res.justifications))},
    )
    return batch, True


# --- Procesamiento ------------------------------------------------------------------------

def process_chunk(batch, *, interpreter=None) -> dict:
    """Procesa UN lote y devuelve el estado. Seguro de repetir."""
    if batch.status in ("DONE", "DONE_WITH_PENDING"):
        return progress(batch)
    res = detect_and_parse(batch.content)
    if not res.ok:
        batch.status = "FAILED"
        batch.stats["errors"] = [f"Línea {n}: {m}" for n, m in res.errors]
        batch.save(update_fields=["status", "stats"])
        return progress(batch)
    batch.status = "PROCESSING"
    try:
        if batch.kind == "ATTENDANCE":
            done = _attendance_chunk(batch, res)
        elif batch.kind == "TIME_OFF":
            done = _timeoff_chunk(batch, res)
        else:
            done = _justifications_chunk(batch, res, interpreter)
    except Exception:  # noqa: BLE001 — el lote queda reanudable, nunca se pierde lo ya guardado
        log.exception("Fallo procesando el lote %s", batch.pk)
        batch.stats["last_error"] = "Ocurrió un error inesperado; puedes reintentar."
        batch.save(update_fields=["status", "stats"])
        return progress(batch)
    if done:
        pending = batch.stats.get("pending", 0)
        batch.status = "DONE_WITH_PENDING" if pending else "DONE"
        _finish(batch)
    batch.save()
    return progress(batch)


def progress(batch) -> dict:
    total = int(batch.stats.get("total", 0))
    return {
        "status": batch.status, "cursor": batch.cursor, "total": total,
        "finished": batch.status in ("DONE", "DONE_WITH_PENDING", "FAILED"),
        "percent": 100 if batch.status in ("DONE", "DONE_WITH_PENDING") else (int(batch.cursor * 100 / total) if total else 0),
        "stats": batch.stats,
    }


def _finish(batch):
    """Recalcula periodos tocados y limpia el contenido si los parámetros lo piden y el periodo está cerrado."""
    from apps.arena_impact.models import MeetingSession

    from apps.core.services import arena_attendance_ai as ai

    if batch.kind == "ATTENDANCE":
        ai.relink_items(batch.series)
        for s in MeetingSession.objects.filter(source_batch=batch, state="HELD"):
            engine.recompute_session(s)
        _reapply_timeoff()
    periods = {s.period for s in MeetingSession.objects.filter(source_batch=batch).select_related("period") if s.period}
    if batch.kind == "JUSTIFICATIONS":
        periods |= {j.period for j in _justification_sessions(batch)}
    for p in periods:
        if p:
            engine.recompute_scores(p)


def _timeoff_chunk(batch, res) -> bool:
    """Las vacaciones se aplican de una vez (son pocas filas): justifican con «day off» a quien faltó sin aviso escrito."""
    from apps.core.services import arena_attendance_timeoff as timeoff

    stats = timeoff.apply_leaves(batch, res)
    batch.stats.update(stats)
    batch.stats["total"] = len(res.leaves)
    batch.cursor = len(res.leaves)
    return True


def _reapply_timeoff():
    """Si las vacaciones se cargaron antes que la asistencia, se aplican a las sesiones nuevas de TODAS las reuniones."""
    from apps.arena_impact.models import ImportBatch
    from apps.core.services import arena_attendance_timeoff as timeoff

    for tb in ImportBatch.objects.filter(kind="TIME_OFF").exclude(content=""):
        timeoff.apply_leaves(tb, detect_and_parse(tb.content))


def _justification_sessions(batch):
    from apps.arena_impact.models import JustificationItem

    return [i.session for i in JustificationItem.objects.filter(justification__batch=batch, session__isnull=False)
            .select_related("session__period")]


# --- Asistencia ---------------------------------------------------------------------------

def _attendance_chunk(batch, res: ParseResult) -> bool:
    from apps.arena_impact.models import AttendanceRecord, MeetingSession

    params, row = ap.for_meeting(batch.series)
    sessions = res.sessions
    chunk = sessions[batch.cursor: batch.cursor + SESSIONS_PER_CHUNK]
    index, names, aliases = matching.load_context()
    by_day: dict = {}
    for d, start, end, dur in sessions:
        by_day.setdefault(d, []).append((start, end, dur))
    attendees: dict[tuple, int] = {}
    for r in res.attendance:
        attendees[(r.day, r.start)] = attendees.get((r.day, r.start), 0) + 1

    pending = int(batch.stats.get("pending", 0)) if batch.cursor else 0
    for day, start, end, dur in chunk:
        with transaction.atomic():
            state = _session_state(batch.series, day, start, end, dur, by_day, attendees, params)
            session, created = MeetingSession.objects.get_or_create(
                series=batch.series, date=day, reported_start=start,
                defaults=dict(reported_end=end, duration_min=dur, state=state, period=engine.period_for(day),
                              source_batch=batch, notes=NOISE_NOTE if state == "CANCELLED" else ""),
            )
            if not created:
                session.duration_min = dur
                session.reported_end = end
                session.period = engine.period_for(day)
                if session.state in ("PENDING_REVIEW", "NO_DATA", "OUT_OF_SERIES") and state != session.state:
                    session.state = state
                session.save()
            merged: dict[str, dict] = {}
            for r in (x for x in res.attendance if x.day == day and x.start == start):
                norm = matching.normalize(r.person)
                m = merged.setdefault(norm, dict(raw=r.person, entered=r.entered, left=r.left, minutes=0,
                                                 connections=0, pct=r.file_pct, hint=r.hint, ext=r.is_external))
                m["minutes"] += r.minutes
                m["connections"] += r.connections
            for norm, m in merged.items():
                rec = AttendanceRecord.objects.filter(session=session, normalized_name=norm).first()
                if rec is None:
                    match = matching.match_person(m["raw"], index, names, aliases, is_external=m["ext"])
                    AttendanceRecord.objects.create(
                        session=session, raw_name=m["raw"], normalized_name=norm, is_external=m["ext"],
                        entered=m["entered"], left=m["left"], minutes=min(m["minutes"], dur), connections=m["connections"],
                        file_pct=m["pct"], file_hint=m["hint"], user_id=match.user_id,
                        match_status=match.status, candidates=match.candidates,
                    )
                else:  # recarga: actualiza tiempos, conserva la asignación ya confirmada
                    rec.minutes, rec.entered, rec.left = min(m["minutes"], dur), m["entered"], m["left"]
                    rec.save(update_fields=["minutes", "entered", "left"])
            unresolved = session.records.filter(match_status__in=["UNASSIGNED", "AMBIGUOUS", "SUGGESTED"]).count()
            pending += unresolved + (1 if session.state == "PENDING_REVIEW" else 0)
            engine.recompute_session(session, params, row)
    batch.cursor += len(chunk)
    batch.stats["pending"] = pending
    return batch.cursor >= len(sessions)


NOISE_NOTE = "Ignorada automáticamente: duró 1 minuto o menos, o tuvo un solo asistente."


def _session_state(series, day, start, end, dur, by_day, attendees, params) -> str:
    """Estado inicial de una sesión del archivo (§7.1). Lo que es ruido (1 min o 1 asistente) se ignora solo."""
    if not engine.in_series(series, day, start, end, params):
        return "OUT_OF_SERIES"
    rivals = [s for s in by_day.get(day, []) if engine.in_series(series, day, s[0], s[1], params)]
    if len(rivals) > 1:
        best = max(rivals, key=lambda s: attendees.get((day, s[0]), 0))
        if best[0] != start:
            return "OUT_OF_SERIES"
    count = attendees.get((day, start), 0)
    if dur <= 1 or count <= 1:
        return "CANCELLED"
    if dur < int(params.min_session_min) or count < int(params.min_attendees):
        return "PENDING_REVIEW"
    return "HELD"


def update_series_schedule(series, weekdays, start, end) -> bool:
    """Guarda días y horario (CDMX) de la serie. Devuelve si cambió algo."""
    weekdays = sorted(int(d) for d in weekdays)
    if series.weekdays == weekdays and series.start_time == start and series.end_time == end:
        return False
    series.weekdays, series.start_time, series.end_time = weekdays, start, end
    series.save(update_fields=["weekdays", "start_time", "end_time"])
    return True


def reclassify_sessions(series) -> int:
    """Re-evalúa las sesiones de estado automático (fuera de serie / por revisar / ignoradas por ruido) con el horario
    y los parámetros vigentes. No toca las que una persona ya decidió (Realizada o Cancelada por revisión)."""
    from apps.arena_impact.models import MeetingSession

    params, _row = ap.for_meeting(series)
    every = list(series.sessions.annotate(n=Count("records")))
    sessions = [x for x in every if x.state in ("OUT_OF_SERIES", "PENDING_REVIEW")
                or (x.state == "CANCELLED" and x.notes == NOISE_NOTE)]
    by_day: dict = {}
    for x in every:
        by_day.setdefault(x.date, []).append((x.reported_start, x.reported_end, x.duration_min))
    attendees = {(x.date, x.reported_start): x.n for x in every}
    moved, periods = 0, set()
    for s in sessions:
        state = _session_state(series, s.date, s.reported_start, s.reported_end, s.duration_min, by_day, attendees, params)
        if state == s.state:
            continue
        s.state = state
        s.notes = NOISE_NOTE if state == "CANCELLED" else ("" if s.notes == NOISE_NOTE else s.notes)
        s.save(update_fields=["state", "notes"])
        engine.recompute_session(s, params)
        moved += 1
        if s.period_id:
            periods.add(s.period)
    for p in periods:
        engine.recompute_scores(p)
    return moved


def mark_series_gaps(series, start, end) -> list:
    """Fechas de la serie dentro del rango sin bloque en el archivo (SIN_DATOS). Solo informativo."""
    from datetime import timedelta

    from apps.arena_impact.models import MeetingSession

    have = set(MeetingSession.objects.filter(series=series, date__range=(start, end)).values_list("date", flat=True))
    days, d = [], start
    while d <= end:
        if d.weekday() in series.weekdays and d not in have:
            days.append(d)
        d += timedelta(days=1)
    return days


# --- Justificaciones -----------------------------------------------------------------------

def _justifications_chunk(batch, res: ParseResult, interpreter) -> bool:
    from apps.arena_impact.models import Justification
    from apps.core.services import arena_attendance_ai as ai

    rows = res.justifications
    chunk = rows[batch.cursor: batch.cursor + AI_ROWS_PER_CHUNK]
    params, row = ap.current()
    # 1) persistir las filas del archivo (idempotente por huella, que incluye la reunión)
    objs = []
    for r in chunk:
        obj, _ = Justification.objects.get_or_create(
            row_hash=scoped_hash(batch.series, r.row_hash),
            defaults=dict(batch=batch, session_date=r.day, sent_at=r.sent_at, author_raw=r.author,
                          covers_raw=r.covers, team_raw=r.team, client_raw=r.client, kind_raw=r.kind_raw,
                          reason_raw=r.reason_raw, original_text=r.original),
        )
        objs.append((r, obj))
    todo = [(r, j) for r, j in objs if j.ai_status in ("PENDING", "FAILED")]
    # 2) interpretar con la IA (o dejar «por interpretar»)
    if todo:
        interpreter = interpreter or ai.default_interpreter()
        outcome = ai.interpret_and_apply(todo, interpreter, params, batch)
        batch.stats["pending"] = int(batch.stats.get("pending", 0)) + outcome.pending
        if outcome.error:
            batch.stats["ai_error"] = outcome.error
    batch.cursor += len(chunk)
    return batch.cursor >= len(rows)


def retry_pending(batch, interpreter=None) -> dict:
    """Reintenta las filas «por interpretar» de un lote ya procesado."""
    from apps.arena_impact.models import Justification
    from apps.core.services import arena_attendance_ai as ai

    params, _ = ap.current()
    res = detect_and_parse(batch.content)
    by_hash = {scoped_hash(batch.series, r.row_hash): r for r in res.justifications}
    todo = [(by_hash[j.row_hash], j) for j in Justification.objects.filter(
        batch=batch, ai_status__in=["PENDING", "FAILED"]) if j.row_hash in by_hash]
    if todo:
        outcome = ai.interpret_and_apply(todo, interpreter or ai.default_interpreter(), params, batch)
        batch.stats["pending"] = outcome.pending
        batch.stats["ai_error"] = outcome.error
        batch.status = "DONE_WITH_PENDING" if outcome.pending else "DONE"
        batch.save()
        _finish(batch)
    return progress(batch)


def purge_batch_contents(period) -> int:
    """Retención: borra el texto crudo de lotes y avisos de un periodo cerrado."""
    from apps.arena_impact.models import ImportBatch, Justification, MeetingSession

    batch_ids = set(MeetingSession.objects.filter(period=period).values_list("source_batch_id", flat=True))
    n = ImportBatch.objects.filter(id__in=batch_ids).update(content="")
    Justification.objects.filter(items__session__period=period).update(original_text="")
    return n


__all__ = ["validate_files", "create_batch", "process_chunk", "retry_pending", "progress", "read_upload", "UploadError",
           "mark_series_gaps", "purge_batch_contents", "update_series_schedule", "reclassify_sessions", "Decimal", "datetime", "timezone", "get_user_model"]
