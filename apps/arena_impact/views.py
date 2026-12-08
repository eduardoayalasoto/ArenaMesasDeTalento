"""Vistas de Impacto Arena (spec 012). Solo orquestan: validan con Forms, llaman servicios y devuelven parciales htmx."""

import json
import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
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
from apps.core.http import is_partial_request
from apps.core.services import arena_attendance_ai_config as ai_cfg
from apps.core.services import arena_attendance_import as imp
from apps.core.services import arena_attendance_matrix as mx
from apps.core.services import arena_attendance_params as ap
from apps.core.services import arena_attendance_review as rv

User = get_user_model()
log = logging.getLogger(__name__)
MANAGE = "arena_attendance.manage"
VIEW = "arena_attendance.view"


def _series():
    return MeetingSeries.objects.filter(is_active=True).order_by("id").first()


def _toast(response, message, variant="success", **extra):
    response["HX-Trigger"] = json.dumps({"toast": {"message": message, "variant": variant}, **extra})
    return response


# --- Carga -------------------------------------------------------------------------------------

@login_required
@requires(MANAGE)
def upload(request):
    return render(request, "arena_impact/upload.html", {
        "page_title": "Asistencia y justificaciones",
        "form": f.UploadForm(),
        "batches": ImportBatch.objects.select_related("series", "uploaded_by")[:10],
        "ai": ai_cfg.status(),
        "series": _series(),
    })


def _read_all(form):
    texts = []
    for up in form.cleaned_data["files"]:
        texts.append((up.name, imp.read_upload(up)))
    return texts


def _validated_report(form):
    """(reporte, mensaje de error): nunca deja subir una excepción cruda a la pantalla."""
    try:
        return imp.validate_files(_read_all(form), _series()), ""
    except imp.UploadError as exc:
        return None, str(exc)
    except Exception:  # noqa: BLE001 - archivo con formato inesperado: mensaje claro, detalle al log
        log.exception("Validación de archivos de asistencia falló")
        return None, "No se pudo leer alguno de los archivos. Revisa que sean los .md que descargaste de Claude, sin editar."


@login_required
@require_POST
@requires(MANAGE)
def validate(request):
    form = f.UploadForm(request.POST, request.FILES)
    if not form.is_valid():
        return render(request, "arena_impact/_validation_report.html", {"form_errors": form.errors["files"]})
    report, error = _validated_report(form)
    if error:
        return render(request, "arena_impact/_validation_report.html", {"form_errors": [error]})
    return render(request, "arena_impact/_validation_report.html", {"report": report, "can_load": all(r["result"].ok for r in report)})


@login_required
@require_POST
@requires(MANAGE)
def create_batch(request):
    form = f.UploadForm(request.POST, request.FILES)
    if not form.is_valid():
        return render(request, "arena_impact/_validation_report.html", {"form_errors": form.errors["files"]})
    report, error = _validated_report(form)
    if error:
        return render(request, "arena_impact/_validation_report.html", {"form_errors": [error]})
    if not all(r["result"].ok for r in report):
        return render(request, "arena_impact/_validation_report.html", {"report": report, "can_load": False})
    batches = []
    for r in sorted(report, key=lambda r: r["result"].kind != "ATTENDANCE"):  # primero la asistencia
        batch, created = imp.create_batch(r["result"], r["text"], _series(), request.user)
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
        period=period, department_id=data["department"].id if data.get("department") else None,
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
    outcome = mx.set_override(outcome.session, outcome.user, form.cleaned_data["state"], form.cleaned_data["reason"],
                              request.user)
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
