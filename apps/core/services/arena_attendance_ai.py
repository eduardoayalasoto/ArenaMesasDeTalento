"""Interpretación de justificaciones con Haiku (spec 012 §7.7, contracts/ai-interpretation.md).

La IA solo propone (tipo, motivo, ids, fecha, confianza). El código valida contra el catálogo enviado,
expande proyectos a miembros con membresía vigente y decide estados. La IA nunca escribe estados ni calificaciones.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import transaction

from apps.core.services import arena_attendance_ai_config as cfg
from apps.core.services import arena_attendance_engine as engine
from apps.core.services import arena_attendance_matching as matching

log = logging.getLogger(__name__)

PROMPT_VERSION = "v1"
PROMPT_PATH = Path(__file__).resolve().parents[2] / "arena_impact" / "prompts" / "interpret_justifications_v1.md"

RESPONSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["filas"],
    "properties": {"filas": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["fila", "es_aviso", "tipo", "motivo", "personas", "proyectos", "excluir_usuario_ids",
                     "fecha_sesion", "nota"],
        "properties": {
            "fila": {"type": "integer"},
            "es_aviso": {"type": "boolean"},
            "tipo": {"type": "string", "enum": ["NO_ATTEND", "LATE", "LEAVE_EARLY", "POSTERIOR", "UNKNOWN"]},
            "motivo": {"type": "string", "enum": ["CLIENT", "TRAINING", "PERSONAL", "HEALTH", "TIME_OFF", "OTHER"]},
            "personas": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["texto", "usuario_id", "confianza"],
                "properties": {"texto": {"type": "string"}, "usuario_id": {"type": ["integer", "null"]},
                               "confianza": {"type": "number"}}}},
            "proyectos": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["texto", "proyecto_id", "confianza"],
                "properties": {"texto": {"type": "string"}, "proyecto_id": {"type": ["integer", "null"]},
                               "confianza": {"type": "number"}}}},
            "excluir_usuario_ids": {"type": "array", "items": {"type": "integer"}},
            "fecha_sesion": {"type": ["string", "null"]},
            "nota": {"type": "string"},
        }}}},
}


class AIUnavailable(Exception):
    """Sin clave, sin red o servicio saturado: el lote queda «por interpretar» (reintentable)."""


class AIFailed(Exception):
    """Rechazo, respuesta inválida o truncada: las filas pasan a captura manual."""


@dataclass
class Outcome:
    pending: int = 0
    error: str = ""


# --- Catálogo ------------------------------------------------------------------------------

def build_catalog() -> dict:
    from apps.catalog.models import Project, ProjectMembership

    User = get_user_model()
    people = list(User.objects.filter(is_active=True).order_by("full_name").values("id", "full_name"))
    members: dict[int, list[int]] = {}
    for pm in ProjectMembership.objects.filter(project__is_active=True, user__is_active=True).values("project_id", "user_id"):
        members.setdefault(pm["project_id"], []).append(pm["user_id"])
    projects = [{"id": p["id"], "nombre": p["name"], "miembros": members.get(p["id"], [])}
                for p in Project.objects.filter(is_active=True).order_by("name").values("id", "name")]
    return {"colaboradores": [{"id": u["id"], "nombre": u["full_name"]} for u in people], "proyectos": projects}


def build_aliases() -> dict:
    from apps.arena_impact.models import PersonAlias, TeamAlias

    return {
        "personas": {a.alias_normalized: a.user_id for a in PersonAlias.objects.all()},
        "equipos": {a.alias_normalized: a.project_id for a in TeamAlias.objects.all()},
    }


# --- Interpretadores ------------------------------------------------------------------------

class NullInterpreter:
    """Sin clave configurada: deja todo «por interpretar»."""

    def interpret(self, rows, catalog, session_dates, aliases):
        raise AIUnavailable("Falta configurar la clave de la IA en Parámetros de Impacto Arena; los avisos quedan por interpretar.")


class AnthropicInterpreter:
    def __init__(self, client=None, model: str | None = None):
        import anthropic

        self._anthropic = anthropic
        self.model = model or cfg.get_model()
        self.last_usage: dict = {}
        self.client = client or anthropic.Anthropic(api_key=cfg.get_api_key(), max_retries=2, timeout=120.0)

    def _messages(self, rows, catalog, session_dates, aliases):
        body = (
            f"<catalogo>{json.dumps(catalog, ensure_ascii=False)}</catalogo>\n"
            f"<alias>{json.dumps(aliases, ensure_ascii=False)}</alias>\n"
            f"<fechas_de_sesion>{json.dumps(sorted(d.isoformat() for d in session_dates))}</fechas_de_sesion>\n"
            f"<avisos>{json.dumps(rows, ensure_ascii=False)}</avisos>"
        )
        return [{"role": "user", "content": body}]

    def interpret(self, rows, catalog, session_dates, aliases):
        a = self._anthropic
        system = PROMPT_PATH.read_text(encoding="utf-8")
        messages = self._messages(rows, catalog, session_dates, aliases)
        for _attempt in range(2):
            try:
                # Sin temperature/top_p/top_k: Haiku 5.5 rechaza valores no predeterminados.
                resp = self.client.messages.create(
                    model=self.model, max_tokens=16000, system=system, messages=messages,
                    output_config={"effort": "low", "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}},
                )
            except (a.RateLimitError, a.APIConnectionError, a.APITimeoutError, a.InternalServerError) as exc:
                raise AIUnavailable("El servicio de IA no respondió; reintenta en un momento.") from exc
            except a.AuthenticationError as exc:
                raise AIUnavailable("La clave de IA no es válida.") from exc
            except a.APIStatusError as exc:
                code = getattr(exc, "status_code", 0)
                if code >= 500:
                    raise AIUnavailable("El servicio de IA no está disponible.") from exc
                raise AIFailed(f"La IA rechazó la solicitud (código {code}).") from exc
            reason = getattr(resp, "stop_reason", "")
            if reason == "refusal":
                raise AIFailed("La IA se negó a procesar este lote.")
            if reason == "max_tokens":
                raise AIFailed("La respuesta de la IA quedó incompleta.")
            text = "".join(getattr(b, "text", "") for b in resp.content)
            try:
                rows_out = json.loads(text)["filas"]
                if not isinstance(rows_out, list):
                    raise ValueError("«filas» no es una lista")
            except (ValueError, KeyError, TypeError) as exc:
                messages = messages + [
                    {"role": "assistant", "content": text or "{}"},
                    {"role": "user", "content": f"Tu respuesta no cumplió el esquema ({exc}). Devuelve solo el JSON válido."},
                ]
                continue
            usage = getattr(resp, "usage", None)
            self.last_usage = {"in": getattr(usage, "input_tokens", 0), "out": getattr(usage, "output_tokens", 0)}
            return rows_out
        raise AIFailed("La IA devolvió una respuesta que no cumple el formato.")


def default_interpreter():
    return AnthropicInterpreter() if cfg.get_api_key() else NullInterpreter()


# --- Validación, expansión y decisión (todo en código) -----------------------------------------

def _is_leader(user, project_ids: set[int] | None = None) -> bool:
    from apps.catalog.models import Project

    if user is None:
        return False
    if getattr(user, "is_lead_flag", False) or getattr(user, "is_director_flag", False):
        return True
    qs = Project.objects.filter(is_active=True)
    if project_ids:
        qs = qs.filter(id__in=project_ids)
    return qs.filter(owner=user).exists() or qs.filter(responsable=user).exists() or qs.filter(validador=user).exists()


def _members_on(project_id: int, day: date, valid_users: set[int]) -> set[int]:
    from apps.catalog.models import ProjectMembership

    out = set()
    for m in ProjectMembership.objects.filter(project_id=project_id):
        if (m.start is None or m.start <= day) and (m.end is None or m.end >= day) and m.user_id in valid_users:
            out.add(m.user_id)
    return out


def _resolve_session(batch, day: date):
    from apps.arena_impact.models import MeetingSession

    cands = list(MeetingSession.objects.filter(series=batch.series, date=day).exclude(state="OUT_OF_SERIES"))
    return cands[0] if len(cands) == 1 else None


def interpret_and_apply(todo, interpreter, params, batch) -> Outcome:
    """`todo` = [(JustificationRow, Justification)]. Interpreta, valida y crea ítems. Nunca pierde lo ya guardado."""
    from apps.arena_impact.models import Justification

    out = Outcome()
    ids = [j.id for _, j in todo]
    catalog = build_catalog()
    aliases = build_aliases()
    session_dates = set(batch.series.sessions.exclude(state="OUT_OF_SERIES").values_list("date", flat=True))
    session_dates |= {r.day for r, _ in todo}
    rows = [
        {"fila": i, "fecha_sesion": r.day.isoformat(),
         "enviado": r.sent_at.strftime("%Y-%m-%dT%H:%M") if r.sent_at else None,
         "avisa": r.author, "justifica_a": r.covers, "equipo": r.team or None, "cliente": r.client or None,
         "justificacion": f"{r.kind_raw}: {r.reason_raw}".strip(": "), "texto_original": r.original}
        for i, (r, _j) in enumerate(todo, start=1)
    ]
    try:
        results = interpreter.interpret(rows, catalog, session_dates, aliases)
    except AIUnavailable as exc:
        Justification.objects.filter(id__in=ids).update(ai_status="PENDING")
        return Outcome(pending=len(todo), error=str(exc))
    except AIFailed as exc:
        Justification.objects.filter(id__in=ids).update(ai_status="FAILED")
        return Outcome(pending=len(todo), error=str(exc))

    by_row = {int(x.get("fila", -1)): x for x in results if isinstance(x, dict)}
    valid_users = {c["id"] for c in catalog["colaboradores"]}
    valid_projects = {p["id"] for p in catalog["proyectos"]}
    meta = {"model": getattr(interpreter, "model", "stub"), "prompt": PROMPT_VERSION,
            "usage": getattr(interpreter, "last_usage", {})}
    index, names, user_aliases = matching.load_context()
    touched = set()
    for i, (r, j) in enumerate(todo, start=1):
        res = by_row.get(i)
        if res is None:
            Justification.objects.filter(pk=j.pk).update(ai_status="PENDING")
            out.pending += 1
            continue
        with transaction.atomic():
            out.pending += _apply_row(batch, r, j, res, params, valid_users, valid_projects, meta,
                                      (index, names, user_aliases), touched)
    for s in touched:
        engine.recompute_session(s)
    return out


def _apply_row(batch, r, j, res, params, valid_users, valid_projects, meta, ctx, touched) -> int:
    from apps.arena_impact.models import JustificationItem, TeamAlias

    index, names, user_aliases = ctx
    User = get_user_model()
    pending = 0
    unresolved: list[dict] = []
    threshold = Decimal(str(params.min_ai_confidence))
    m = matching.match_person(r.author, index, names, user_aliases)
    author = User.objects.filter(pk=m.user_id).first() if m.user_id else None
    j.author_user = author

    if not res.get("es_aviso", True):
        j.ai_status, j.ai_raw = "DONE", {**meta, "response": res, "not_a_notice": True}
        j.save()
        return 0

    valid_kinds = ("NO_ATTEND", "LATE", "LEAVE_EARLY", "POSTERIOR")
    kind = res.get("tipo") if res.get("tipo") in valid_kinds else None
    if kind is None and r.kind in valid_kinds:
        kind = r.kind
    reason = res.get("motivo") if res.get("motivo") in {"CLIENT", "TRAINING", "PERSONAL", "HEALTH", "TIME_OFF", "OTHER"} else "OTHER"
    kind_unknown = kind is None or r.kind == "UNKNOWN"
    kind = kind or "NO_ATTEND"

    day = r.day
    try:
        if res.get("fecha_sesion"):
            day = date.fromisoformat(res["fecha_sesion"])
    except ValueError:
        day = r.day
    session = _resolve_session(batch, day)

    persons: dict[int, dict] = {}
    for p in res.get("personas", []):
        uid, conf = p.get("usuario_id"), Decimal(str(p.get("confianza", 0)))
        if uid is None or uid not in valid_users:
            unresolved.append({"texto": p.get("texto", ""), "motivo": "sin coincidencia en el catálogo"})
            pending += 1
            continue
        persons[uid] = {"via": "PERSON", "conf": conf, "project": None}
    excluded = {u for u in res.get("excluir_usuario_ids", []) if u in valid_users}
    project_ids: set[int] = set()
    for pr in res.get("proyectos", []):
        pid, conf = pr.get("proyecto_id"), Decimal(str(pr.get("confianza", 0)))
        if pid is None or pid not in valid_projects:
            unresolved.append({"texto": pr.get("texto", ""), "motivo": "equipo sin proyecto único"})
            continue
        project_ids.add(pid)
        for uid in _members_on(pid, day, valid_users) - excluded:
            persons.setdefault(uid, {"via": "TEAM", "conf": conf, "project": pid})
    for uid in excluded:
        persons.pop(uid, None)
    if author and author.id in persons:
        persons[author.id]["via"] = "SELF"

    leader = _is_leader(author, project_ids or None) if author else False
    for uid, d in persons.items():
        status, note = "ACCEPTED", ""
        if kind == "POSTERIOR":
            status = "LATE_NOTICE"
        if d["conf"] < threshold:
            status, note = "TO_CONFIRM", "confianza baja de la IA"
        if session is None:
            status, note = "TO_CONFIRM", "sin sesión"
        if kind_unknown:
            status, note = "TO_CONFIRM", "tipo de aviso desconocido"
        third = author is None or uid != author.id
        if third and params.third_party_justification != "anyone" and status == "ACCEPTED":
            if params.third_party_justification == "always_confirm" or not leader:
                status, note = "TO_CONFIRM", "justifica a un tercero sin ser líder"
        if status == "TO_CONFIRM":
            pending += 1
        JustificationItem.objects.get_or_create(
            justification=j, user_id=uid, session=session,
            defaults=dict(kind=kind, reason=reason, via=d["via"], project_id=d["project"],
                          confidence=min(d["conf"], Decimal("1")), status=status,
                          deadline_verified=j.sent_at is not None, source="AI", note=note),
        )
        if session is not None:
            touched.add(session)
    j.ai_status = "DONE"
    j.ai_raw = {**meta, "response": res, "unresolved": unresolved}
    j.save()
    for pr in res.get("proyectos", []):
        if pr.get("proyecto_id") in valid_projects and Decimal(str(pr.get("confianza", 0))) >= threshold:
            norm = matching.normalize(pr.get("texto", ""))
            if norm:
                TeamAlias.objects.get_or_create(alias_normalized=norm, defaults={"project_id": pr["proyecto_id"]})
    return pending


def relink_items(series) -> int:
    """Liga a su sesión los avisos que se cargaron antes que la asistencia."""
    from apps.arena_impact.models import JustificationItem, MeetingSession

    n = 0
    for item in JustificationItem.objects.filter(session__isnull=True, justification__batch__series=series) \
            .select_related("justification"):
        cands = list(MeetingSession.objects.filter(series=series, date=item.justification.session_date)
                     .exclude(state="OUT_OF_SERIES"))
        if len(cands) == 1:
            item.session = cands[0]
            if item.note == "sin sesión":
                item.status = "LATE_NOTICE" if item.kind == "POSTERIOR" else "ACCEPTED"
                item.note = ""
            item.save()
            n += 1
    return n
