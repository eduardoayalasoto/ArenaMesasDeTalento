"""Vacaciones / «day off» de Odoo (Time Off, hr.leave) para justificar ausencias (spec 012).

Un .xlsx de Odoo se convierte a un texto JSON normalizado (así viaja por el mismo flujo de lotes que los .md) y de
ahí se aplica: solo cuentan las solicitudes en estado «Approved»; el resto (por aprobar, segunda aprobación,
rechazadas o canceladas) se omite. La persona se identifica por nombre y los días por su rango de fechas.
"""

from __future__ import annotations

import hashlib
import io
import json
from itertools import islice
from datetime import date, datetime, timedelta

from django.db import transaction

from apps.core.services import arena_attendance_matching as matching

FORMAT = "odoo-time-off"
COLUMNS = {"employee": "employee", "start date": "start", "end date": "end", "status": "status",
           "description": "description", "duration (days)": "days"}
MAX_ROWS = 5000
APPROVED = {"approved", "aprobado", "aprobada"}


class TimeOffFormatError(Exception):
    pass


def _day(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def xlsx_to_text(raw: bytes) -> str:
    """Lee el .xlsx de Odoo y devuelve el JSON normalizado (determinista, para huella y para guardar en el lote)."""
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - archivo que no es un xlsx válido
        raise TimeOffFormatError("No es un archivo .xlsx válido.") from exc
    try:
        sheet = wb.active
        if sheet is None or not hasattr(sheet, "iter_rows"):
            raise TimeOffFormatError("El archivo no tiene una hoja con datos.")
        rows = list(islice(sheet.iter_rows(max_col=12, values_only=True), MAX_ROWS + 2))
    except TimeOffFormatError:
        raise
    except Exception as exc:  # noqa: BLE001 - XML corrupto u hoja ilegible
        raise TimeOffFormatError("No se pudo leer la hoja del archivo.") from exc
    finally:
        wb.close()
    if len(rows) > MAX_ROWS + 1:
        raise TimeOffFormatError(f"Tiene más de {MAX_ROWS} filas: exporta un solo semestre.")
    if not rows:
        raise TimeOffFormatError("El archivo está vacío.")
    header = {str(c or "").strip().lower(): i for i, c in enumerate(rows[0])}
    missing = [name for name in ("employee", "start date", "end date", "status") if name not in header]
    if missing:
        raise TimeOffFormatError("Faltan columnas de Odoo: " + ", ".join(missing) + ". Exporta «Time Off» con esas columnas.")
    out = []
    for r in rows[1:]:
        if not any(r):
            continue
        get = lambda key: r[header[key]] if key in header and header[key] < len(r) else None  # noqa: E731
        start, end = _day(get("start date")), _day(get("end date"))
        out.append({
            "employee": " ".join(str(get("employee") or "").split()),
            "start": start.isoformat() if start else "",
            "end": (end or start).isoformat() if (end or start) else "",
            "status": str(get("status") or "").strip(),
            "description": str(get("description") or "").strip(),
        })
    return json.dumps({"format": FORMAT, "rows": out}, ensure_ascii=False, sort_keys=True, indent=0)


def is_timeoff_text(text: str) -> bool:
    return text.lstrip().startswith("{") and f'"format": "{FORMAT}"' in text[:200]


def parse_timeoff(text: str):
    """ParseResult de tipo TIME_OFF con `leaves` = solicitudes aprobadas y avisos de lo omitido."""
    from apps.core.services.arena_attendance_parsers import ParseResult

    res = ParseResult(kind="TIME_OFF", sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())
    try:
        data = json.loads(text)
    except ValueError:
        res.errors.append((1, "El contenido del lote de vacaciones no es válido."))
        return res
    skipped: dict[str, int] = {}
    leaves = []
    for n, r in enumerate(data.get("rows", []), start=2):
        start = date.fromisoformat(r["start"]) if r.get("start") else None
        end = date.fromisoformat(r["end"]) if r.get("end") else start
        if not r.get("employee") or start is None:
            res.errors.append((n, "Fila sin empleado o sin fecha de inicio."))
            continue
        if r.get("status", "").strip().lower() not in APPROVED:
            skipped[r.get("status") or "sin estado"] = skipped.get(r.get("status") or "sin estado", 0) + 1
            continue
        leaves.append({"line": n, "employee": r["employee"], "start": start, "end": max(start, end),
                       "description": r.get("description", "")})
    res.leaves = leaves
    if skipped:
        res.warnings.append("Se omitieron por no estar aprobadas: " + ", ".join(f"{v} en «{k}»" for k, v in sorted(skipped.items())) + ".")
    if leaves:
        res.header = {"periodo": f"{min(l['start'] for l in leaves):%d/%m/%Y} – {max(l['end'] for l in leaves):%d/%m/%Y}"}
    return res


def leave_days(leave) -> list[date]:
    days, d = [], leave["start"]
    while d <= leave["end"]:
        days.append(d)
        d += timedelta(days=1)
    return days


def apply_leaves(batch, res) -> dict:
    """Justifica con «day off» a quien faltó a una sesión de la serie durante una vacación aprobada.

    Solo crea el aviso si esa persona NO tiene ya uno escrito (ni aceptado ni por confirmar) para esa sesión.
    Seguro de repetir. Devuelve contadores para el reporte.
    """
    from apps.arena_impact.models import Justification, JustificationItem, MeetingSession

    index, names, aliases = matching.load_context()
    sessions = list(MeetingSession.objects.filter(state="HELD"))     # las vacaciones aplican a TODAS las reuniones
    stats = {"justified": 0, "duplicate": 0, "has_written": 0, "unmatched": [], "no_session": 0}
    touched = set()
    for leave in res.leaves:
        match = matching.match_person(leave["employee"], index, names, aliases)
        if match.status != "CONFIRMED" or not match.user_id:
            if leave["employee"] not in stats["unmatched"]:
                stats["unmatched"].append(leave["employee"])
            continue
        hits = [s for s in sessions if leave["start"] <= s.date <= leave["end"]]
        if not hits:
            stats["no_session"] += 1
        for session in hits:
            every = list(JustificationItem.objects.filter(session=session, user_id=match.user_id))
            if any(i.source == "RULE" and i.reason == "TIME_OFF" for i in every):
                stats["duplicate"] += 1          # ya registrada (mismo archivo u otro traslapado), incluso si se rechazó a mano
                continue
            if any(i.status != "REJECTED" for i in every):
                stats["has_written"] += 1
                continue
            row_hash = hashlib.sha256(f"timeoff|{batch.pk}|{match.user_id}|{session.date}|{session.pk}".encode()).hexdigest()
            with transaction.atomic():
                just, _ = Justification.objects.get_or_create(row_hash=row_hash, defaults=dict(
                    batch=batch, period=session.period, session_date=session.date, author_raw="Odoo (Time Off)", covers_raw=leave["employee"],
                    reason_raw="Day off aprobado", original_text=leave["description"], ai_status="DONE"))
                JustificationItem.objects.get_or_create(justification=just, user_id=match.user_id, session=session, defaults=dict(
                    kind="NO_ATTEND", reason="TIME_OFF", via="SELF", confidence=1, status="ACCEPTED", source="RULE",
                    note="Day off aprobado en Odoo."))
            stats["justified"] += 1
            touched.add(session)
    from apps.core.services import arena_attendance_engine as engine

    periods = set()
    for s in touched:
        engine.recompute_session(s)
        if s.period_id:
            periods.add(s.period)
    for p in periods:
        engine.recompute_scores(p)
    return stats
