"""Analizadores de los `.md` de Impacto Arena (spec 012, contracts/file-formats.md).

Funciones puras: reciben texto y devuelven un `ParseResult`; no tocan la BD.
Errores = rechazo del archivo (con línea); advertencias = se procesa y se informa.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

CDMX = ZoneInfo("America/Mexico_City")
EMPTY = {"", "—", "-", "–"}

NO_SESSIONS_LINE = "Sin sesiones con reporte de asistencia en el periodo revisado."
NO_NOTICES_LINE = "Sin avisos de ausencia en el periodo revisado."

# Prefijo de «Justificación» -> tipo interno
KIND_PREFIXES = {
    "no asiste": "NO_ATTEND",
    "llega tarde": "LATE",
    "sale antes": "LEAVE_EARLY",
    "aviso posterior": "POSTERIOR",
}


@dataclass
class AttendanceRow:
    line: int
    day: date
    start: time
    end: time
    duration_min: int
    person: str
    entered: time | None
    left: time | None
    minutes: int
    connections: int
    file_pct: int | None
    hint: str
    is_external: bool


@dataclass
class JustificationRow:
    line: int
    day: date
    sent_at: datetime | None
    author: str
    covers: str
    team: str
    client: str
    kind: str          # NO_ATTEND / LATE / LEAVE_EARLY / POSTERIOR / UNKNOWN
    kind_raw: str
    reason_raw: str
    original: str
    row_hash: str


@dataclass
class ParseResult:
    kind: str = ""                      # ATTENDANCE / JUSTIFICATIONS
    chat: str = ""
    header: dict = field(default_factory=dict)
    attendance: list[AttendanceRow] = field(default_factory=list)
    justifications: list[JustificationRow] = field(default_factory=list)
    leaves: list[dict] = field(default_factory=list)   # vacaciones aprobadas de Odoo (kind TIME_OFF)
    errors: list[tuple[int, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sha256: str = ""
    notes: str = ""

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def sessions(self) -> list[tuple[date, time, time, int]]:
        seen: dict[tuple, tuple] = {}
        for r in self.attendance:
            seen.setdefault((r.day, r.start), (r.day, r.start, r.end, r.duration_min))
        return sorted(seen.values())


def normalize_content(text: str) -> str:
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip() + "\n"


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_content(text).encode("utf-8")).hexdigest()


# --- Utilidades de celdas ------------------------------------------------------------------

_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_TIME = re.compile(r"^(\d{1,2}):(\d{2})$")
_RANGE = re.compile(r"^(\d{1,2}:\d{2})\s*[–—-]\s*(\d{1,2}:\d{2})$")
_DATETIME = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4})\s+(\d{1,2}:\d{2})$")


def parse_date(s: str) -> date | None:
    m = _DATE.match(s.strip())
    if not m:
        return None
    try:
        return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None


def parse_time(s: str) -> time | None:
    m = _TIME.match(s.strip())
    if not m:
        return None
    h, mi = int(m[1]), int(m[2])
    if h > 23 or mi > 59:
        return None
    return time(h, mi)


def parse_duration(s: str) -> int | None:
    """`H:MM` -> minutos (puede superar 23 h)."""
    m = _TIME.match(s.strip())
    if not m or int(m[2]) > 59:
        return None
    return int(m[1]) * 60 + int(m[2])


def parse_sent(s: str) -> datetime | None:
    m = _DATETIME.match(s.strip())
    if not m:
        return None
    d, t = parse_date(m[1]), parse_time(m[2])
    if not d or not t:
        return None
    return datetime.combine(d, t, tzinfo=CDMX)


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _split_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    # `\|` escapado dentro de una celda
    parts = re.split(r"(?<!\\)\|", line)
    return [p.replace("\\|", "|").strip() for p in parts]


def _clean(cell: str) -> str:
    return "" if cell.strip() in EMPTY else cell.strip()


def _table(lines: list[str]) -> tuple[list[str] | None, list[tuple[int, list[str]]]]:
    """Primera tabla Markdown: (encabezados normalizados, [(n.º de línea, celdas)])."""
    header: list[str] | None = None
    rows: list[tuple[int, list[str]]] = []
    for i, raw in enumerate(lines, start=1):
        s = raw.strip()
        if not s.startswith("|"):
            if header is not None and rows is not None and s == "" and rows:
                break
            continue
        cells = _split_row(s)
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        rows.append((i, cells))
    return header, rows


def _col(header: list[str], *names: str) -> int | None:
    for n in names:
        for idx, h in enumerate(header):
            if h == n.lower():
                return idx
    return None


def _cell(cells: list[str], idx: int | None) -> str:
    return _clean(cells[idx]) if idx is not None and idx < len(cells) else ""


# --- Cabecera ---------------------------------------------------------------------------

def _parse_header(text: str, res: ParseResult) -> list[str]:
    lines = text.split("\n")
    title = next((ln for ln in lines if ln.startswith("# ")), "")
    m = re.match(r"#\s*(Asistencia|Justificaciones)\s*[·•|-]\s*(.+)$", title)
    if not m:
        res.errors.append((1, "El archivo no inicia con «# Asistencia · <chat>» ni «# Justificaciones · <chat>»."))
        return lines
    res.kind = "ATTENDANCE" if m[1] == "Asistencia" else "JUSTIFICATIONS"
    res.chat = m[2].strip()
    for ln in lines:
        mm = re.match(r"^\s*-\s*\*\*(.+?):\*\*\s*(.*)$", ln)
        if mm:
            res.header[mm[1].strip().lower()] = mm[2].strip()
    per = re.match(r"(\d{1,2}/\d{1,2}/\d{4})\s+al\s+(\d{1,2}/\d{1,2}/\d{4})", res.header.get("periodo", ""))
    if per:
        res.header["period_start"] = parse_date(per[1])
        res.header["period_end"] = parse_date(per[2])
    gen = re.match(r"(\d{1,2}/\d{1,2}/\d{4})\s+(\d{1,2}:\d{2})", res.header.get("generado", ""))
    if gen:
        res.header["generated_at"] = parse_sent(f"{gen[1]} {gen[2]}")
    if "## Notas" in text:
        res.notes = text.split("## Notas", 1)[1].strip()
    return lines


# --- Asistencia -------------------------------------------------------------------------

def parse_attendance(text: str) -> ParseResult:
    text = normalize_content(text)
    res = ParseResult(sha256=content_hash(text))
    lines = _parse_header(text, res)
    if res.errors:
        return res
    if res.kind != "ATTENDANCE":
        res.errors.append((1, "Este archivo es de justificaciones, no de asistencia."))
        return res
    if NO_SESSIONS_LINE in text:
        res.header["sessions_declared"] = 0
        return res
    header, rows = _table(lines)
    if header is None:
        res.errors.append((1, "No se encontró la tabla de asistencia."))
        return res
    ix = {
        "fecha": _col(header, "fecha"), "sesion": _col(header, "sesión", "sesion"),
        "dur": _col(header, "duración sesión", "duracion sesion"), "persona": _col(header, "persona"),
        "ent": _col(header, "entrada"), "sal": _col(header, "salida"),
        "tiempo": _col(header, "tiempo en junta"), "con": _col(header, "conexiones"),
        "pct": _col(header, "% de la junta"), "obs": _col(header, "observación", "observacion"),
    }
    required = {"fecha": "Fecha", "sesion": "Sesión", "dur": "Duración sesión", "persona": "Persona",
                "ent": "Entrada", "sal": "Salida", "tiempo": "Tiempo en junta", "con": "Conexiones"}
    missing = [label for key, label in required.items() if ix[key] is None]
    if missing:
        res.errors.append((1, "Faltan columnas obligatorias: " + ", ".join(missing) + "."))
        return res

    seen: set[tuple] = set()
    for line_no, cells in rows:
        day = parse_date(_cell(cells, ix["fecha"]))
        rng = _RANGE.match(_cell(cells, ix["sesion"]))
        dur = parse_duration(_cell(cells, ix["dur"]))
        person = _cell(cells, ix["persona"])
        entered = parse_time(_cell(cells, ix["ent"])) if _cell(cells, ix["ent"]) else None
        left = parse_time(_cell(cells, ix["sal"])) if _cell(cells, ix["sal"]) else None
        mins = parse_duration(_cell(cells, ix["tiempo"]))
        conn_raw = _cell(cells, ix["con"])
        if not day:
            res.errors.append((line_no, "Fecha inválida (se espera DD/MM/AAAA)."))
            continue
        if not rng:
            res.errors.append((line_no, "Sesión inválida (se espera HH:MM–HH:MM)."))
            continue
        if dur is None:
            res.errors.append((line_no, "Duración de la sesión inválida (se espera H:MM)."))
            continue
        if not person:
            res.errors.append((line_no, "La persona está vacía."))
            continue
        if mins is None:
            res.errors.append((line_no, "«Tiempo en junta» inválido (se espera H:MM)."))
            continue
        start, end = parse_time(rng[1]), parse_time(rng[2])
        if entered and left and _minutes(left) < _minutes(entered):
            res.errors.append((line_no, "La salida es anterior a la entrada."))
            continue
        if mins > dur + 1:
            res.errors.append((line_no, "El tiempo en junta supera la duración de la sesión."))
            continue
        pct_raw = _cell(cells, ix["pct"]).rstrip("%")
        external = bool(re.search(r"\((externo|invitado)\)", person, re.I))
        key = (day, start, person.lower())
        if key in seen:
            res.warnings.append(f"Línea {line_no}: «{person}» aparece dos veces en la misma sesión; se suman los tiempos.")
        seen.add(key)
        res.attendance.append(AttendanceRow(
            line=line_no, day=day, start=start, end=end, duration_min=dur, person=person,
            entered=entered, left=left, minutes=mins,
            connections=int(conn_raw) if conn_raw.isdigit() else 1,
            file_pct=int(pct_raw) if pct_raw.isdigit() else None,
            hint=_cell(cells, ix["obs"]), is_external=external,
        ))
    declared = re.match(r"\d+", res.header.get("sesiones", ""))
    if declared:
        res.header["sessions_declared"] = int(declared[0])
        if int(declared[0]) != len(res.sessions):
            res.warnings.append(
                f"El archivo declara {declared[0]} sesiones pero contiene {len(res.sessions)}; revisa que esté completo."
            )
    return res


# --- Justificaciones -------------------------------------------------------------------

def split_kind(justification: str) -> tuple[str, str, str]:
    """«Llega tarde: sesión con cliente» -> (LATE, «Llega tarde», «sesión con cliente»)."""
    if ":" in justification:
        prefix, reason = justification.split(":", 1)
    else:
        prefix, reason = justification, ""
    kind = KIND_PREFIXES.get(prefix.strip().lower(), "UNKNOWN")
    return kind, prefix.strip(), reason.strip()


def parse_justifications(text: str) -> ParseResult:
    text = normalize_content(text)
    res = ParseResult(sha256=content_hash(text))
    lines = _parse_header(text, res)
    if res.errors:
        return res
    if res.kind != "JUSTIFICATIONS":
        res.errors.append((1, "Este archivo es de asistencia, no de justificaciones."))
        return res
    read_from = parse_date(res.header.get("chat leído desde", ""))
    res.header["read_from"] = read_from
    if read_from and res.header.get("period_start") and read_from > res.header["period_start"]:
        res.warnings.append(
            f"El chat se leyó desde {read_from:%d/%m/%Y}, posterior al inicio del periodo: puede faltar información."
        )
    if NO_NOTICES_LINE in text:
        return res
    header, rows = _table(lines)
    if header is None:
        res.errors.append((1, "No se encontró la tabla de justificaciones."))
        return res
    ix = {
        "fecha": _col(header, "fecha"), "enviado": _col(header, "enviado"), "avisa": _col(header, "avisa"),
        "cubre": _col(header, "justifica a"), "equipo": _col(header, "equipo"), "cliente": _col(header, "cliente"),
        "just": _col(header, "justificación", "justificacion"), "orig": _col(header, "texto original"),
    }
    required = {"fecha": "Fecha", "avisa": "Avisa", "cubre": "Justifica a", "just": "Justificación"}
    missing = [label for key, label in required.items() if ix[key] is None]
    if missing:
        res.errors.append((1, "Faltan columnas obligatorias: " + ", ".join(missing) + "."))
        return res
    generated = res.header.get("generated_at")
    for line_no, cells in rows:
        day = parse_date(_cell(cells, ix["fecha"]))
        if not day:
            res.errors.append((line_no, "Fecha inválida (se espera DD/MM/AAAA)."))
            continue
        sent_raw = _cell(cells, ix["enviado"])
        sent = parse_sent(sent_raw) if sent_raw else None
        if sent_raw and sent is None:
            res.warnings.append(f"Línea {line_no}: «Enviado» no tiene formato DD/MM/AAAA HH:MM; se trata como desconocido.")
        if sent and generated and sent > generated:
            res.warnings.append(f"Línea {line_no}: «Enviado» es posterior a la fecha de generación del archivo.")
        author, covers = _cell(cells, ix["avisa"]), _cell(cells, ix["cubre"])
        team, client = _cell(cells, ix["equipo"]), _cell(cells, ix["cliente"])
        kind, kind_raw, reason = split_kind(_cell(cells, ix["just"]))
        original = _cell(cells, ix["orig"])
        digest = hashlib.sha256(
            "|".join([day.isoformat(), sent.isoformat() if sent else "", author, covers, original or reason]).encode()
        ).hexdigest()
        res.justifications.append(JustificationRow(
            line=line_no, day=day, sent_at=sent, author=author, covers=covers, team=team, client=client,
            kind=kind, kind_raw=kind_raw, reason_raw=reason, original=original, row_hash=digest,
        ))
    return res


def detect_and_parse(text: str) -> ParseResult:
    """Decide por el encabezado si es asistencia o justificaciones."""
    from apps.core.services import arena_attendance_timeoff as timeoff

    if timeoff.is_timeoff_text(text):
        return timeoff.parse_timeoff(text)
    head = normalize_content(text)[:200]
    if head.startswith("# Justificaciones"):
        return parse_justifications(text)
    return parse_attendance(text)
