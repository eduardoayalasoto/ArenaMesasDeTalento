"""Vistas de Impacto Arena (spec 012). Solo orquestan: validan con Forms, llaman servicios y devuelven parciales htmx."""

import json
from decimal import Decimal
import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.arena_impact import forms as f
from apps.arena_impact.models import (
    AttendanceRecord,
    ImportBatch,
    JustificationItem,
    MeetingSeries,
    MeetingSession,
    SessionOutcome,
)
from apps.access.decorators import requires
from apps.catalog.models import EvaluationPeriod
from apps.core.http import hx_done, is_partial_request
from apps.core.services import arena_attendance_ai_config as ai_cfg
from apps.core.services import arena_attendance_import as imp
from apps.core.services import arena_attendance_matrix as mx
from apps.core.services import arena_attendance_params as ap
from apps.core.services import arena_attendance_review as rv
from apps.core.services.arena_impact_scheme import SchemeError

User = get_user_model()
log = logging.getLogger(__name__)
MANAGE = "arena_attendance.manage"
VIEW = "arena_attendance.view"


def _series():
    """Reunión recurrente por omisión (Junta Semanal); la carga exige elegir la reunión explícitamente."""
    return MeetingSeries.objects.filter(is_active=True).order_by("id").first()


def _selected_meeting(request):
    """Reunión elegida en `?reunion=<id>` (activa), o None."""
    raw = request.GET.get("reunion", "")
    return MeetingSeries.objects.filter(pk=raw, is_active=True).first() if raw.isdigit() else None


def _toast(response, message, variant="success", **extra):
    response["HX-Trigger"] = json.dumps({"toast": {"message": message, "variant": variant}, **extra})
    return response


# --- Carga -------------------------------------------------------------------------------------

def _prompts_context(meeting):
    from apps.core.services import arena_impact_meetings as meetings_svc

    if meeting is None:
        return {"meeting": None}
    return {"meeting": meeting,
            "attendance_prompt": meetings_svc.render_prompt("ATTENDANCE", meeting),
            "justifications_prompt": meetings_svc.render_prompt("JUSTIFICATIONS", meeting)}


@login_required
@requires(MANAGE)
def upload(request):
    meeting = _selected_meeting(request)
    return render(request, "arena_impact/upload.html", {
        "page_title": "Asistencia y justificaciones",
        "form": f.UploadForm(initial={"reunion": meeting.pk if meeting else ""}),
        "batches": ImportBatch.objects.select_related("series", "uploaded_by")[:10],
        "ai": ai_cfg.status(),
        "meeting": meeting,
        **_prompts_context(meeting),
    })


@login_required
@requires(MANAGE)
def meeting_prompts(request):
    """Prompts de asistencia y justificaciones de la reunión elegida (parcial htmx)."""
    return render(request, "arena_impact/_prompts_box.html", _prompts_context(_selected_meeting(request)))


def _read_all(form):
    texts = []
    for up in form.cleaned_data["files"]:
        texts.append((up.name, imp.read_upload(up)))
    return texts


def _validated_report(form):
    """(reporte, mensaje de error): nunca deja subir una excepción cruda a la pantalla."""
    try:
        return imp.validate_files(_read_all(form), form.cleaned_data["reunion"]), ""
    except imp.UploadError as exc:
        return None, str(exc)
    except Exception:  # noqa: BLE001 - archivo con formato inesperado: mensaje claro, detalle al log
        log.exception("Validación de archivos de asistencia falló")
        return None, "No se pudo leer alguno de los archivos. Revisa que sean los .md que descargaste de Claude, sin editar."


def _upload_errors(form) -> list[str]:
    return [str(e) for errs in form.errors.values() for e in errs]


@login_required
@require_POST
@requires(MANAGE)
def validate(request):
    form = f.UploadForm(request.POST, request.FILES)
    if not form.is_valid():
        return render(request, "arena_impact/_validation_report.html", {"form_errors": _upload_errors(form)})
    report, error = _validated_report(form)
    if error:
        return render(request, "arena_impact/_validation_report.html", {"form_errors": [error]})
    return render(request, "arena_impact/_validation_report.html", {
        "report": report, "can_load": all(r["result"].ok for r in report), "meeting": form.cleaned_data["reunion"]})


@login_required
@require_POST
@requires(MANAGE)
def create_batch(request):
    form = f.UploadForm(request.POST, request.FILES)
    if not form.is_valid():
        return render(request, "arena_impact/_validation_report.html", {"form_errors": _upload_errors(form)})
    report, error = _validated_report(form)
    if error:
        return render(request, "arena_impact/_validation_report.html", {"form_errors": [error]})
    if not all(r["result"].ok for r in report):
        return render(request, "arena_impact/_validation_report.html", {"report": report, "can_load": False})
    batches = []
    for r in sorted(report, key=lambda r: r["result"].kind != "ATTENDANCE"):  # primero la asistencia
        batch, created = imp.create_batch(r["result"], r["text"], form.cleaned_data["reunion"], request.user)
        batches.append({"batch": batch, "created": created, "name": r["name"]})
    return render(request, "arena_impact/_progress_list.html", {"items": batches})


@login_required
@require_POST
@requires(MANAGE)
def process(request, batch_id):
    batch = get_object_or_404(ImportBatch, pk=batch_id)
    if request.POST.get("retry") and batch.kind == "JUSTIFICATIONS":
        state = imp.retry_pending(batch)
    else:
        state = imp.process_chunk(batch)
    return render(request, "arena_impact/_progress.html", {"batch": batch, "state": state})


# --- Revisión ------------------------------------------------------------------------------------

def _review_context(request):
    return {
        "names": rv.pending_names(), "sessions": rv.pending_sessions(), "items": rv.pending_items(),
        "out_of_series": rv.out_of_series_sessions(),
        "unparsed": rv.pending_justifications(),
        "name_form": f.NameAssignForm(), "notice_form": f.NoticeDecisionForm(), "session_form": f.SessionStateForm(),
        "manual_form": f.ManualNoticeForm(),
    }


@login_required
@requires(MANAGE)
def review(request):
    ctx = _review_context(request)
    ctx["page_title"] = "Revisión de asistencia"
    return render(request, "arena_impact/review.html", ctx)


def _review_response(request, message, variant="success"):
    resp = render(request, "arena_impact/_review_lists.html", _review_context(request))
    return _toast(resp, message, variant, **{"matrix-changed": True})


@login_required
@require_POST
@requires(MANAGE)
def review_name(request, record_id):
    record = get_object_or_404(AttendanceRecord.objects.select_related("session"), pk=record_id)
    form = f.NameAssignForm(request.POST)
    if not form.is_valid():
        return _review_response(request, "Elige a la persona para asignar el nombre.", "error")
    if form.cleaned_data["action"] == "external":
        rv.mark_external(record, request.user)
        return _review_response(request, "Marcado como externo.")
    rv.assign_name(record, form.cleaned_data["user"], request.user)
    return _review_response(request, "Nombre asignado; se recordará para próximas cargas.")


@login_required
@require_POST
@requires(MANAGE)
def review_notice(request, item_id):
    """Un cambio de radio (Aceptar/Rechazar) se guarda al instante. Responde solo la etiqueta de la fila para que
    la lista no se reordene ni se pierda el estado de los demás avisos."""
    item = get_object_or_404(JustificationItem, pk=item_id)
    form = f.NoticeDecisionForm(request.POST)
    if not form.is_valid():
        resp = HttpResponse("", status=422)
        resp["HX-Reswap"] = "none"
        return _toast(resp, "Decisión no válida.", "error")
    rv.decide_item(item, form.cleaned_data["decision"], request.user, form.cleaned_data["note"])
    resp = render(request, "arena_impact/_notice_state.html", {"decision": form.cleaned_data["decision"]})
    return _toast(resp, "Aviso guardado.", **{"matrix-changed": True})


@login_required
@require_POST
@requires(MANAGE)
def review_notices_save(request):
    """Guardar al final: todo lo que sigue pendiente se guarda según su radio (Aceptar por omisión)."""
    decisions = {}
    for key, value in request.POST.items():
        if key.startswith("decision_") and value in ("accept", "reject") and key[9:].isdigit():
            decisions[int(key[9:])] = value
    accepted, rejected = rv.save_notice_decisions(decisions, request.user)
    if not (accepted or rejected):
        return _review_response(request, "No había avisos pendientes por guardar.", "info")
    return _review_response(request, f"Avisos guardados: {accepted} aceptado(s), {rejected} rechazado(s).")


@login_required
@require_POST
@requires(MANAGE)
def review_session(request, session_id):
    session = get_object_or_404(MeetingSession, pk=session_id)
    form = f.SessionStateForm(request.POST)
    if not form.is_valid():
        return _review_response(request, "Estado no válido.", "error")
    state, note = form.cleaned_data["state"], form.cleaned_data["note"]
    if state == "CANCELLED" and not note:
        note = "Descartada a mano: no fue la junta."
    rv.set_session_state(session, state, request.user, note)
    return _review_response(request, "Sesión actualizada.")


@login_required
@require_POST
@requires(MANAGE)
def manual_notice(request):
    form = f.ManualNoticeForm(request.POST)
    if not form.is_valid():
        return _review_response(request, "Revisa los datos del aviso manual.", "error")
    d = form.cleaned_data
    rv.add_manual_notice(user=d["user"], session=d["session"], kind=d["kind"], reason=d["reason"],
                         actor=request.user, note=d["note"])
    return _review_response(request, "Aviso capturado.")


# --- Matriz ---------------------------------------------------------------------------------------

def _default_period():
    return EvaluationPeriod.objects.filter(status="ABIERTO").first() or EvaluationPeriod.objects.order_by("-start_date").first()


def _matrix_from_request(request):
    form = f.MatrixFilterForm(request.GET or None)
    data = form.cleaned_data if form.is_bound and form.is_valid() else {}
    period = data.get("period") or _default_period()
    matrix = mx.build(
        period=period, meeting=data.get("reunion"), department_id=data["department"].id if data.get("department") else None,
        project_id=data["project"].id if data.get("project") else None, q=data.get("q", ""),
        state=data.get("state", ""), reason=data.get("reason", ""),
    )
    return form, matrix


@login_required
@requires(VIEW)
def matrix(request):
    form, m = _matrix_from_request(request)
    ctx = {"page_title": "Matriz de asistencia", "form": form, "matrix": m, "labels": mx.STATE_LABELS,
           "styles": mx.STATE_STYLE, "query": request.GET.urlencode(),
           "can_manage": request.user.is_authenticated and _can_manage(request.user)}
    template = "arena_impact/_matrix_table.html" if is_partial_request(request) else "arena_impact/matrix.html"
    return render(request, template, ctx)


def _can_manage(user) -> bool:
    from apps.access import services as access

    return access.has(user, MANAGE)


@login_required
@requires(VIEW)
def cell(request, user_id, session_id):
    outcome = get_object_or_404(
        SessionOutcome.objects.select_related("user", "session", "item", "item__justification"),
        user_id=user_id, session_id=session_id)
    return _cell_response(request, outcome)


def _cell_response(request, outcome, form=None):
    records = AttendanceRecord.objects.filter(session=outcome.session, user=outcome.user)
    items = JustificationItem.objects.filter(session=outcome.session, user=outcome.user).select_related("justification")
    return render(request, "arena_impact/_cell_modal.html", {
        "o": outcome, "records": records, "items": items, "labels": mx.STATE_LABELS,
        "form": form or f.OverrideForm(initial={"state": outcome.override_state, "reason": outcome.override_reason}),
        "can_manage": _can_manage(request.user),
    })


@login_required
@require_POST
@requires(MANAGE)
def override(request, user_id, session_id):
    outcome = get_object_or_404(SessionOutcome.objects.select_related("user", "session"),
                                user_id=user_id, session_id=session_id)
    form = f.OverrideForm(request.POST)
    if not form.is_valid():
        return _cell_response(request, outcome, form)
    try:
        outcome = mx.set_override(outcome.session, outcome.user, form.cleaned_data["state"],
                                  form.cleaned_data["reason"], request.user)
    except SchemeError as exc:
        form.add_error("reason", exc.message)
        return _cell_response(request, outcome, form)
    resp = _cell_response(request, outcome)
    return _toast(resp, "Ajuste guardado.", **{"matrix-changed": True})


@login_required
@requires(VIEW)
def export(request):
    _form, m = _matrix_from_request(request)
    resp = HttpResponse(mx.to_csv(m), content_type="text/csv; charset=utf-8")
    name = m.period.name if m.period else "periodo"
    resp["Content-Disposition"] = f'attachment; filename="asistencia_{name}.csv"'
    return resp


# --- Configuración -------------------------------------------------------------------------------

def _ai_panel_response(request, form, *, toast=None):
    resp = render(request, "arena_impact/_ai_panel.html", {"ai": ai_cfg.status(), "ai_form": form})
    return _toast(resp, *toast) if toast else resp


@login_required
@requires(MANAGE)
def settings_page(request):
    from django.contrib import messages
    from django.shortcuts import redirect

    from apps.arena_impact.models import ImpactParameterSet

    params, row = ap.current()
    series = _series()
    if request.method == "POST":
        form = f.ParametersForm(request.POST)
        if form.is_valid():
            values = form.to_values(dict(params))
            d = form.cleaned_data
            schedule_changed = bool(series) and imp.update_series_schedule(
                series, d["series_weekdays"], d["series_start"], d["series_end"])
            rules_changed = values != dict(params)
            if rules_changed:
                ap.create_version(values, user=request.user, note=d["note"])
            if rules_changed or schedule_changed:
                moved = imp.reclassify_sessions(series) if series else 0
                n = ap.recompute_open_periods(actor=request.user)
                extra = f" {moved} sesión(es) cambiaron de estado con el nuevo horario." if moved else ""
                messages.success(request, f"Reglas guardadas. Se recalcularon {n} celda(s) de periodos abiertos.{extra}")
            else:
                messages.info(request, "No hubo cambios en las reglas.")
            return redirect("app_settings")
    else:
        form = f.ParametersForm(initial=f.ParametersForm.initial_from(params, series))
    status = ai_cfg.status()
    return render(request, "arena_impact/settings.html", {
        "page_title": "Configuración", "form": form, "row": row, "ai": status,
        "ai_form": f.AIConfigForm(initial={"ai_model": status["model"]}, current_model=status["model"]),
        "versions": ImpactParameterSet.objects.select_related("created_by")[:8],
        "reasons": [form[f"reason_{k}"] for k, _ in f.REASONS],
        "excluded_count": len(form["excluded_user_ids"].value() or []),
    })


@login_required
@require_POST
@requires(MANAGE)
def settings_ai(request):
    """Guardado automático (htmx) del modelo y la clave de la IA; responde el panel ya actualizado."""
    current = ai_cfg.status()
    form = f.AIConfigForm(request.POST, current_model=current["model"])
    if not form.is_valid():
        return _ai_panel_response(request, form, toast=("Revisa la clave de la IA.", "error"))
    new_key, model = form.cleaned_data["ai_api_key"], form.cleaned_data["ai_model"]
    ai_cfg.save(api_key=new_key, model=model, user=request.user)
    msg = "Clave de la IA guardada." if new_key else "Modelo de la IA guardado."
    fresh = f.AIConfigForm(initial={"ai_model": model}, current_model=model)
    return _ai_panel_response(request, fresh, toast=(msg, "success"))


@login_required
@require_POST
@requires(MANAGE)
def settings_ai_clear(request):
    from django.contrib import messages
    from django.shortcuts import redirect

    ai_cfg.save(model=ai_cfg.status()["model"], clear_key=True, user=request.user)
    messages.success(request, "Se quitó la clave guardada en la plataforma.")
    return redirect("app_settings")


@login_required
@require_POST
@requires(MANAGE)
def settings_preview(request):
    params, _row = ap.current()
    form = f.ParametersForm(request.POST)
    if not form.is_valid():
        return render(request, "arena_impact/_preview.html", {"errors": form.errors})
    preview = ap.preview_impact(form.to_values(dict(params)))
    return render(request, "arena_impact/_preview.html", {"preview": preview})


# --- «Usar» sugerencia ---------------------------------------------------------------------------

@login_required
@require_POST
@requires(MANAGE)
def use_suggestion(request, user_id, period_id):
    user = get_object_or_404(User, pk=user_id, is_superuser=False)
    period = get_object_or_404(EvaluationPeriod, pk=period_id)
    try:
        mx.apply_suggestion(user, period, request.user)
    except mx.SuggestionError as exc:
        resp = HttpResponse("", status=409)
        resp["HX-Reswap"] = "none"
        return _toast(resp, str(exc), "error")
    resp = HttpResponse("")
    resp["HX-Refresh"] = "true"
    return _toast(resp, f"Calificación sugerida aplicada a {user.full_name}.")


# --- Catálogo de reuniones y eventos (spec 013) --------------------------------------------------------

MEETINGS = "arena_meetings.manage"
MEETING_LABELS = {"name": "Nombre", "kind": "Tipo", "attendance_chat": "Chat de la reunión",
                  "justification_chat": "Chat de justificaciones", "start_time": "Inicio", "end_time": "Fin",
                  "event_dates": "Fechas", "weekdays": "Días", "rules": "Reglas propias", "is_active": "Activa"}
WEEKDAY_SHORT = {0: "Lun", 1: "Mar", 2: "Mié", 3: "Jue", 4: "Vie", 5: "Sáb", 6: "Dom"}


def _schedule_text(m) -> str:
    if m.is_event:
        dates = ", ".join(d[8:10] + "/" + d[5:7] + "/" + d[:4] for d in (m.event_dates or []))
        return dates or "Sin fechas"
    days = ", ".join(WEEKDAY_SHORT.get(d, "?") for d in (m.weekdays or []))
    if not (m.start_time and m.end_time):
        return "Sin horario"
    return f"{days} {m.start_time:%H:%M}–{m.end_time:%H:%M}"


def _meeting_rows(request):
    from django.db.models import Count, Q

    q, state = request.GET.get("q", "").strip(), request.GET.get("state", "").strip()
    qs = MeetingSeries.objects.annotate(n_sessions=Count("sessions")).order_by("-is_active", "name")
    if state == "activas":
        qs = qs.filter(is_active=True)
    elif state == "inactivas":
        qs = qs.filter(is_active=False)
    for token in q.split():
        qs = qs.filter(Q(name__icontains=token) | Q(slug__icontains=token) | Q(attendance_chat__icontains=token))
    rows = list(qs.select_related("owner"))
    from apps.arena_impact.models import SchemeWeight

    weighted = set(SchemeWeight.objects.filter(weight_pct__gt=0, scheme__status__in=("DRAFT", "ACTIVE"))
                   .values_list("meeting_id", flat=True))
    for m in rows:
        m.schedule = _schedule_text(m)
        params, _row = ap.for_meeting(m)
        m.present_pct = params["present_threshold_pct"]
        m.absent_pct = params["absent_threshold_pct"]
        m.bands_text = f.format_fault_bands(params["fault_bands"])
        m.custom_rules = bool(m.rules)
        m.can_delete = m.n_sessions == 0 and m.pk not in weighted
        m.delete_confirm_id = f"delete-meeting-{m.pk}"
        m.delete_message = f"¿Eliminar «{m.name}»? No tiene sesiones ni ponderación; esta acción no se puede deshacer."
        m.toggle_confirm_id = f"toggle-meeting-{m.pk}"
        m.toggle_message = (f"¿Desactivar «{m.name}»? Dejará de aparecer para cargar archivos; su historial se conserva."
                            if m.is_active else f"¿Activar «{m.name}»?")
    return rows, q, state


@login_required
@requires(MEETINGS)
def meetings(request):
    rows, q, state = _meeting_rows(request)
    ctx = {"page_title": "Reuniones y eventos", "rows": rows, "q": q, "state": state,
           "state_options": (("activas", "Solo activas"), ("inactivas", "Solo inactivas")),
           "clear_url": reverse("arena_impact:meetings") if (q or state) else ""}
    template = "arena_impact/_meeting_rows.html" if is_partial_request(request) else "arena_impact/meetings.html"
    return render(request, template, ctx)


@login_required
@requires(MEETINGS)
def meeting_edit(request, pk=None):
    from apps.core.services import arena_impact_meetings as meetings_svc
    from apps.core.services import audit

    if not request.headers.get("HX-Request"):
        return redirect("arena_impact:meetings")
    obj = get_object_or_404(MeetingSeries, pk=pk) if pk else None
    form = f.MeetingForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        changed_schedule = form.schedule_changed
        saved, created, changed = audit.save_form(form, request.user, "Reunión", MEETING_LABELS)
        moved = 0
        if changed_schedule or created:
            moved = imp.reclassify_sessions(saved) if not created else 0
        msg = (f"Creaste la reunión «{saved.name}»." if created else
               (f"Actualizaste la reunión «{saved.name}»." if changed else "No hubo cambios que guardar."))
        if moved:
            msg += f" {moved} sesión(es) cambiaron de estado con el nuevo horario."
        resp = hx_done(msg, "success" if changed else "info", refresh="meetings-changed", close="close-meeting-drawer")
        return resp
    counts = meetings_svc.session_counts(obj) if obj else {}
    from apps.core.services.audit import history

    return render(request, "arena_impact/_meeting_drawer_form.html", {
        "form": form, "obj": obj, "counts": counts,
        "weighted": meetings_svc.weighted_areas(obj) if obj else [],
        "post_url": reverse("arena_impact:meeting_edit", args=[obj.pk]) if obj else reverse("arena_impact:meeting_new"),
        "history": history("Reunión", obj.pk) if obj else (),
        "title": "Editar reunión" if obj else "Nueva reunión",
    })


@login_required
@require_POST
@requires(MEETINGS)
def meeting_toggle(request, pk):
    from django.contrib import messages

    from apps.catalog.models import CatalogAuditLog

    from apps.core.services import arena_impact_meetings as meetings_svc
    from apps.core.services import audit

    meeting = get_object_or_404(MeetingSeries, pk=pk)
    try:
        meetings_svc.toggle(meeting)
    except meetings_svc.MeetingError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        audit.log(request.user, "Reunión", meeting, CatalogAuditLog.Action.UPDATED, f"Activa: {'Sí' if meeting.is_active else 'No'}")
        messages.success(request, f"{'Activaste' if meeting.is_active else 'Desactivaste'} la reunión «{meeting.name}».")
    return redirect("arena_impact:meetings")


# --- Esquema de Impacto Arena (matriz de ponderación) --------------------------------------------------

SCHEME = "arena_scheme.manage"


def _scheme_period(request):
    from apps.core.services.period_lifecycle import resolve_requested_period

    return resolve_requested_period(request, fallback=_default_period)


def _scheme_for(period):
    from apps.arena_impact.models import ImpactScheme
    from apps.core.services import arena_impact_scheme as sch

    scheme = ImpactScheme.objects.filter(period=period).first()
    if scheme is None and period.status != "CERRADO":
        scheme = sch.ensure_scheme(period)
    return scheme


def _scheme_context(request, period, scheme, *, form=None, errors=None, posted=None, confirm_counts=None):
    import json

    from apps.core.services import arena_impact_scheme as sch

    if scheme is None:
        return {"period": period, "scheme": None, "meetings": [], "rows": [], "readonly": True,
                "periods": EvaluationPeriod.objects.order_by("-start_date")}
    meetings, rows = sch.build_matrix(scheme)
    errors = errors or {}
    init = {}
    for r in rows:
        d = r["department"]
        if posted is not None:   # tras un error se conserva lo que la persona escribió
            vals = [posted.get((d.id, m.id), v) for m, v in r["values"]]
            r["values"] = [(m, x) for (m, _v), x in zip(r["values"], vals, strict=True)]
            r["total"] = sum(vals)
            r["ok"] = r["total"] == sch.HUNDRED
        r["error"] = errors.get(d.id, "")
        for m, v in r["values"]:
            init[f"{d.id}_{m.id}"] = float(v)
    return {
        "period": period, "scheme": scheme, "meetings": meetings, "rows": rows, "form": form,
        "readonly": scheme.is_frozen or period.status == "CERRADO",
        "init_json": json.dumps(init), "dept_ids": [r["department"].id for r in rows],
        "periods": EvaluationPeriod.objects.order_by("-start_date"), "confirm_counts": confirm_counts,
        "has_previous": sch.previous_scheme(period) is not None,
        "any_inactive_weighted": any(not m.is_active for m in meetings),
    }


def _scheme_rows(request):
    """Un esquema por periodo (relación 1 a 1): filas del índice con sus indicadores."""
    from django.db.models import Q

    from apps.arena_impact.models import ImpactScheme
    from apps.core.services import arena_impact_scheme as sch

    q, state = request.GET.get("q", "").strip(), request.GET.get("state", "").strip()
    qs = ImpactScheme.objects.select_related("period").order_by("-period__start_date")
    if state:
        qs = qs.filter(period__status=state)
    for token in q.split():
        qs = qs.filter(Q(period__name__icontains=token) | Q(note__icontains=token))
    depts = sch.departments()
    rows = []
    for scheme_obj in qs:
        saved = sch.weights_by_dept(scheme_obj)
        complete = sum(1 for d in depts if sum(saved.get(d.id, {}).values(), Decimal("0")) == sch.HUNDRED)
        meetings_used = {mid for row in saved.values() for mid, w in row.items() if w > 0}
        scheme_obj.n_meetings = len(meetings_used)
        scheme_obj.areas_complete, scheme_obj.areas_total = complete, len(depts)
        scheme_obj.editable = not scheme_obj.is_frozen and scheme_obj.period.status != "CERRADO"
        rows.append(scheme_obj)
    return rows, q, state


@login_required
@requires(SCHEME)
def scheme(request):
    from apps.arena_impact.models import ImpactScheme

    rows, q, state = _scheme_rows(request)
    without = EvaluationPeriod.objects.exclude(pk__in=ImpactScheme.objects.values("period_id")).exists()
    return render(request, "arena_impact/scheme.html", {
        "page_title": "Esquema de Impacto Arena", "rows": rows, "q": q, "state": state, "can_create": without,
        "state_options": [(v, label) for v, label in EvaluationPeriod.Status.choices],
        "clear_url": reverse("arena_impact:scheme") if (q or state) else ""})


def _scheme_drawer_response(request, period, scheme_obj, *, toast=None):
    ctx = _scheme_context(request, period, scheme_obj)
    resp = render(request, "arena_impact/_scheme_drawer.html", ctx)
    return _toast(resp, *toast, **{"schemes-changed": True}) if toast else resp


@login_required
@requires(SCHEME)
def scheme_edit(request, pk):
    from apps.arena_impact.models import ImpactScheme

    scheme_obj = get_object_or_404(ImpactScheme.objects.select_related("period"), pk=pk)
    return _scheme_drawer_response(request, scheme_obj.period, scheme_obj)


@login_required
@requires(SCHEME)
def scheme_new(request):
    """Alta de un esquema: se elige el periodo (solo los que aún no tienen uno) y se abre su matriz."""
    from apps.arena_impact.models import ImpactScheme
    from apps.core.services import arena_impact_scheme as sch

    available = EvaluationPeriod.objects.exclude(pk__in=ImpactScheme.objects.values("period_id")).order_by("-start_date")
    error = ""
    if request.method == "POST":
        period = available.filter(pk=request.POST.get("period") or 0).first()
        if period is None:
            error = "Elige un periodo que todavía no tenga esquema."
        else:
            scheme_obj = sch.ensure_scheme(period, user=request.user)
            return _scheme_drawer_response(request, period, scheme_obj,
                                           toast=(f"Creaste el esquema de {period.name}. Revisa la matriz y guarda.", "success"))
    return render(request, "arena_impact/_scheme_new_form.html", {"periods": available, "error": error})


def _scheme_post_parts(request):
    from apps.core.services import arena_impact_scheme as sch

    period = get_object_or_404(EvaluationPeriod, pk=request.POST.get("period") or 0)
    scheme_obj = _scheme_for(period)
    depts = sch.departments()
    meetings = sch.matrix_meetings(scheme_obj) if scheme_obj else []
    return period, scheme_obj, depts, meetings


@login_required
@require_POST
@requires(SCHEME)
def scheme_save(request):
    from apps.core.services import arena_impact_scheme as sch

    period, scheme_obj, depts, meetings = _scheme_post_parts(request)
    if scheme_obj is None or scheme_obj.is_frozen or period.status == "CERRADO":
        resp = HttpResponse("", status=403)
        resp["HX-Reswap"] = "none"
        return _toast(resp, "El esquema de un periodo cerrado es de solo lectura.", "error")
    form = f.SchemeForm(request.POST, departments=depts, meetings=meetings)
    if not form.is_valid():
        resp = render(request, "arena_impact/_scheme_matrix.html",
                      _scheme_context(request, period, scheme_obj, form=form))
        return _toast(resp, "Revisa los números de la matriz.", "error")
    values = form.values()
    errors = sch.validate_values(values, depts, meetings)
    if errors:
        resp = render(request, "arena_impact/_scheme_matrix.html",
                      _scheme_context(request, period, scheme_obj, form=form, errors=errors, posted=values))
        return _toast(resp, "Cada área debe sumar exactamente 100 %.", "error")
    counts = sch.affected_counts(period)
    if counts["results"] and not form.cleaned_data["confirm"]:
        resp = render(request, "arena_impact/_scheme_matrix.html",
                      _scheme_context(request, period, scheme_obj, form=form, posted=values, confirm_counts=counts))
        return resp
    try:
        out = sch.save_matrix(scheme_obj, values, user=request.user, note=form.cleaned_data["note"] or None)
    except sch.SchemeError as exc:
        resp = HttpResponse("", status=422)
        resp["HX-Reswap"] = "none"
        return _toast(resp, " ".join(exc.messages), "error")
    resp = render(request, "arena_impact/_scheme_matrix.html", _scheme_context(request, period, _scheme_for(period)))
    return _toast(resp, "Esquema guardado." if out["saved"] else "No hubo cambios que guardar.",
                  "success" if out["saved"] else "info", **{"schemes-changed": True})


@login_required
@require_POST
@requires(SCHEME)
def scheme_preview(request):
    from apps.core.services import arena_impact_scheme as sch

    period, scheme_obj, depts, meetings = _scheme_post_parts(request)
    form = f.SchemeForm(request.POST, departments=depts, meetings=meetings)
    if scheme_obj is None or not form.is_valid():
        return render(request, "arena_impact/_scheme_preview.html", {"errors": True})
    values = form.values()
    return render(request, "arena_impact/_scheme_preview.html", {
        "rows": sch.preview(scheme_obj, values), "errors": sch.validate_values(values, depts, meetings)})


@login_required
@require_POST
@requires(SCHEME)
def scheme_copy(request):
    from apps.core.services import arena_impact_scheme as sch

    period = get_object_or_404(EvaluationPeriod, pk=request.POST.get("period") or 0)
    scheme_obj = _scheme_for(period)
    try:
        if scheme_obj is None:
            raise sch.SchemeError("No hay esquema para este periodo.")
        n = sch.copy_from_previous(scheme_obj, user=request.user)
    except sch.SchemeError as exc:
        resp = render(request, "arena_impact/_scheme_matrix.html", _scheme_context(request, period, scheme_obj))
        return _toast(resp, " ".join(exc.messages), "error")
    resp = render(request, "arena_impact/_scheme_matrix.html", _scheme_context(request, period, scheme_obj))
    return _toast(resp, f"Copiaste {n} ponderación(es) del periodo anterior. Revisa y guarda.", "info")


# --- Calificaciones de Impacto Arena (listado maestro) -------------------------------------------------

SCORES_VIEW, SCORES_ADJUST = "arena_scores.view", "arena_scores.adjust"
REASON_LABELS = {"sin_datos": "Sin datos en el periodo", "sin_esquema": "El área no tiene ponderación en el esquema",
                 "sin_area": "La persona no tiene área", "baja": "Persona dada de baja", "cambio_de_area": "Cambió de área"}


def _can(user, key):
    from apps.access import services as access

    return access.has(user, key)


def _scores_query(request):
    from django.db.models import F, Q

    from apps.arena_impact.models import ImpactResult

    form = f.ScoresFilterForm(request.GET or None)
    data = form.cleaned_data if form.is_bound and form.is_valid() else {}
    period = data.get("period") or _default_period()
    qs = ImpactResult.objects.filter(period=period).select_related("user", "department").order_by("user__full_name")
    if data.get("department"):
        qs = qs.filter(department=data["department"])
    state = data.get("state")
    if state == "pending":
        qs = (qs.exclude(status="LEGACY").filter(final_score__isnull=False)
              .filter(Q(published_score__isnull=True) | ~Q(published_score=F("final_score"))))
    elif state:
        qs = qs.filter(status=state)
    for token in (data.get("q") or "").split():
        qs = qs.filter(Q(user__full_name__icontains=token) | Q(user__email__icontains=token))
    return form, period, qs


@login_required
@requires(SCORES_VIEW)
def scores(request):
    from django.db.models import Count

    from apps.arena_impact.models import ImpactResult

    form, period, qs = _scores_query(request)
    rows = list(qs)
    for r in rows:
        r.delta = (r.final_score - r.calculated) if (r.final_score is not None and r.calculated is not None) else None
    summary = dict(ImpactResult.objects.filter(period=period).values_list("status").annotate(n=Count("id")))
    ctx = {"page_title": "Calificaciones de Impacto Arena", "form": form, "period": period, "rows": rows,
           "summary": summary, "query": request.GET.urlencode(),
           "can_adjust": _can(request.user, SCORES_ADJUST),
           "readonly": period is not None and period.status == "CERRADO"}
    template = "arena_impact/_scores_table.html" if is_partial_request(request) else "arena_impact/scores.html"
    return render(request, template, ctx)


def _detail_context(request, result, form=None):
    reasons = [REASON_LABELS.get(r, r) for r in result.review_reasons or []]
    return {"r": result, "meetings": result.breakdown.get("meetings", []), "reasons": reasons,
            "adjustments": result.adjustments.select_related("actor"), "form": form or f.AdjustForm(),
            "can_adjust": _can(request.user, SCORES_ADJUST) and result.status != "LEGACY"}


def _result_or_404(pk):
    from apps.arena_impact.models import ImpactResult

    return get_object_or_404(ImpactResult.objects.select_related("user", "department", "period"), pk=pk)


@login_required
@requires(SCORES_VIEW)
def score_detail(request, pk):
    return render(request, "arena_impact/_score_drawer.html", _detail_context(request, _result_or_404(pk)))


@login_required
@require_POST
@requires(SCORES_ADJUST)
def score_adjust(request, pk):
    from apps.core.services import arena_impact_scheme as sch

    result = _result_or_404(pk)
    form = f.AdjustForm(request.POST)
    if form.is_valid():
        try:
            sch.add_adjustment(result, mode=form.cleaned_data["mode"], value=form.cleaned_data["value"],
                               reason=form.cleaned_data["reason"], actor=request.user)
        except sch.SchemeError as exc:
            form.add_error(None, " ".join(exc.messages))
        else:
            result = _result_or_404(pk)
            resp = render(request, "arena_impact/_score_drawer.html", _detail_context(request, result))
            return _toast(resp, "Ajuste guardado.", "success", **{"scores-changed": True})
    return render(request, "arena_impact/_score_drawer.html", _detail_context(request, result, form))


@login_required
@require_POST
@requires(SCORES_ADJUST)
def score_reviewed(request, pk):
    from apps.core.services import arena_impact_scheme as sch

    result = _result_or_404(pk)
    sch.mark_reviewed(result, actor=request.user)
    resp = render(request, "arena_impact/_score_drawer.html", _detail_context(request, _result_or_404(pk)))
    return _toast(resp, "Marcada como revisada.", "success", **{"scores-changed": True})


@login_required
@requires(SCORES_ADJUST)
def scores_publish(request):
    from apps.core.services import arena_impact_scheme as sch

    period = get_object_or_404(EvaluationPeriod, pk=request.GET.get("period") or request.POST.get("period") or 0)
    form = f.PublishForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            out = sch.publish(period, actor=request.user, include_review=form.cleaned_data["include_review"],
                              reason=form.cleaned_data["reason"])
        except sch.SchemeError as exc:
            form.add_error(None, " ".join(exc.messages))
        else:
            msg = f"Publicaste {out['published']} calificación(es)"
            if out["skipped"]:
                msg += f"; {out['skipped']} quedaron en «Revisar» sin publicar"
            if out["failed"]:
                msg += f"; {len(out['failed'])} fallaron"
            resp = HttpResponse("")
            resp["HX-Reswap"] = "none"
            return _toast(resp, msg + ".", "warning" if out["failed"] else "success",
                          **{"scores-changed": True, "close-publish-modal": True})
    rows = sch.publish_preview(period)
    return render(request, "arena_impact/_publish_modal_body.html", {
        "period": period, "rows": rows, "form": form,
        "n_review": sum(1 for x in rows if x["needs_review"]), "n_ready": sum(1 for x in rows if not x["needs_review"])})


@login_required
@requires(SCORES_VIEW)
def scores_export(request):
    import csv
    import io

    _form, period, qs = _scores_query(request)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Persona", "Área", "Calculada", "Final", "Publicada", "Estado", "Motivos de revisión"])
    for r in qs:
        w.writerow([r.user.full_name, r.department.name if r.department else "", r.calculated or "", r.final_score or "",
                    r.published_score or "", r.get_status_display(), "; ".join(REASON_LABELS.get(x, x) for x in r.review_reasons)])
    resp = HttpResponse("﻿" + buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="impacto_arena_{period.name if period else "periodo"}.csv"'
    return resp


@login_required
@require_POST
@requires(MEETINGS)
def meeting_delete(request, pk):
    from django.contrib import messages

    from apps.catalog.models import CatalogAuditLog
    from apps.core.services import audit

    meeting = get_object_or_404(MeetingSeries, pk=pk)
    from apps.arena_impact.models import SchemeWeight

    if meeting.sessions.exists() or SchemeWeight.objects.filter(meeting=meeting).exclude(weight_pct=0).exists():
        messages.error(request, f"«{meeting.name}» ya tiene sesiones o ponderación: desactívala en lugar de eliminarla.")
    else:
        name = meeting.name
        SchemeWeight.objects.filter(meeting=meeting).delete()
        audit.log(request.user, "Reunión", meeting, CatalogAuditLog.Action.DELETED, f"Eliminó la reunión «{name}»")
        meeting.delete()
        messages.success(request, f"Eliminaste la reunión «{name}».")
    return redirect("arena_impact:meetings")
