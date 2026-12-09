"""Tableros, vista de área, avance del periodo y exportes."""

import json

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from apps.catalog.vigencia import evaluable_q
from apps.catalog.models import Area, EvaluationPeriod, Project, ProjectMembership, SeniorityLevel
from apps.access import services as access
from apps.access.decorators import requires, requires_any
from apps.access.registry import Scope
from apps.core.services import final_flow, period_lifecycle, permissions, scoring
from apps.evaluations.models import (
    FeedbackResponsible,
    FinalScore,
    OwnershipEvaluation,
    ValueDeliveryEvaluation,
)


def _open_period():
    return EvaluationPeriod.objects.filter(status=EvaluationPeriod.Status.ABIERTO).first()


def _resolve_period(request):
    """Periodo a mostrar: el indicado en `?periodo=<id>` (histórico, cualquier
    estatus) o, por defecto, el Abierto vigente (spec 002-ciclo-vida-periodos, FR-007)."""
    return period_lifecycle.resolve_requested_period(request, fallback=_open_period)


def build_results(subject, period):
    """Arma el contexto del informe de resultados (estilo slide) de una persona.

    Para Leads: projects viene de membresías (ownership es transversal) y
    lead_eval es la OwnershipEvaluation con project=None.
    Para el resto: comportamiento original.
    """
    final = final_flow.recompute_final_score(subject, period)
    weight = getattr(subject.level, "weight", None)
    # Desglose del pilar Ownership por categoría (spec 008): solo si hay más de una.
    ownership_categories = scoring.ownership_pillar_breakdown(subject, period)
    if len(ownership_categories) < 2:
        ownership_categories = []

    from apps.evaluations.models import ArenaImpactScore, TalentSessionNote
    impact = ArenaImpactScore.objects.filter(user=subject, period=period).first()
    arena_notes = impact.notes if impact and impact.notes else ""

    talent_note = TalentSessionNote.objects.filter(user=subject, period=period).first()
    feedback_session = talent_note if talent_note and talent_note.has_feedback_session else None

    if subject.is_lead:
        lead_eval = (
            OwnershipEvaluation.objects.filter(
                user=subject, project__isnull=True, period=period
            ).first()
        )
        member_projects = list(
            subject.memberships.select_related("project")
            .filter(evaluable_q("project__")).order_by("project__name")
        )
        vd_evals = {
            vd.project_id: vd
            for vd in ValueDeliveryEvaluation.objects.filter(
                period=period,
                project__in=[m.project_id for m in member_projects],
                status=ValueDeliveryEvaluation.Status.VALIDADA,
            ).select_related("evaluator")
        }
        projects = [
            {
                "evaluation": None,
                "project": m.project,
                "ownership_score": None,
                "vd_score": vd_evals[m.project_id].score if m.project_id in vd_evals else None,
                "vd_evaluator": vd_evals[m.project_id].evaluator if m.project_id in vd_evals else None,
                "vd_comments": vd_evals[m.project_id].comments if m.project_id in vd_evals else "",
                "closed": None,
                "is_lead_project": True,
            }
            for m in member_projects
        ]
        feedback = [lead_eval] if lead_eval and lead_eval.is_submitted else []
        vd_comment_rows = [row for row in projects if row["vd_comments"]]
        return {
            "final": final, "weight": weight, "projects": projects,
            "feedback": feedback, "arena_notes": arena_notes,
            "lead_eval": lead_eval, "vd_comment_rows": vd_comment_rows,
            "feedback_session": feedback_session,
            "ownership_categories": ownership_categories,
        }

    # Colaborador normal
    evals = list(
        OwnershipEvaluation.objects.filter(user=subject, period=period)
        .select_related("project").order_by("project__name")
    )
    vd_evals = {
        vd.project_id: vd
        for vd in ValueDeliveryEvaluation.objects.filter(
            period=period, project__in=[e.project_id for e in evals],
            status=ValueDeliveryEvaluation.Status.VALIDADA,
        ).select_related("evaluator")
    }
    projects = [
        {
            "evaluation": e,
            "project": e.project,
            "ownership_score": e.score,
            "vd_score": vd_evals[e.project_id].score if e.project_id in vd_evals else None,
            "vd_evaluator": vd_evals[e.project_id].evaluator if e.project_id in vd_evals else None,
            "vd_comments": vd_evals[e.project_id].comments if e.project_id in vd_evals else "",
            "closed": e.is_submitted,
            "is_lead_project": False,
        }
        for e in evals
    ]
    feedback = [e for e in evals if e.is_submitted]
    vd_comment_rows = [row for row in projects if row["vd_comments"]]
    return {
        "final": final, "weight": weight, "projects": projects,
        "feedback": feedback, "arena_notes": arena_notes,
        "lead_eval": None, "vd_comment_rows": vd_comment_rows,
        "feedback_session": feedback_session,
        "ownership_categories": ownership_categories,
    }


class HomeView(LoginRequiredMixin, TemplateView):
    """Mi tablero = mi informe de resultados (unificado)."""

    template_name = "dashboards/my_results.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["page_title"] = "Mi tablero"
        period = _resolve_period(self.request)
        ctx["period"] = period
        ctx["periods"] = EvaluationPeriod.objects.all()
        if period:
            ctx.update(build_results(self.request.user, period))
        return ctx


@login_required
@requires("people.results.view", Scope.AREA)
def my_area(request):
    """Lista de colaboradores visibles con su avance y calificación (RN-14/15)."""
    period = _resolve_period(request)
    users = permissions.visible_users(request.user).select_related("area", "level")

    # Filtros
    level_code = request.GET.get("level")
    if level_code:
        users = users.filter(level__code=level_code)

    finals = {}
    submitted_counts = {}
    if period:
        finals = {f.user_id: f for f in FinalScore.objects.filter(period=period, user__in=users)}
        for ev in OwnershipEvaluation.objects.filter(
            period=period, user__in=users, status=OwnershipEvaluation.Status.ENVIADA
        ):
            submitted_counts[ev.user_id] = submitted_counts.get(ev.user_id, 0) + 1

    rows = [
        {"user": u, "final": finals.get(u.id), "submitted": submitted_counts.get(u.id, 0)}
        for u in users
    ]
    return render(request, "dashboards/my_area.html", {
        "page_title": "Mi área",
        "rows": rows,
        "period": period,
        "periods": EvaluationPeriod.objects.all(),
        "levels": SeniorityLevel.objects.all(),
        "level_filter": level_code or "",
    })


@login_required
@requires_any("people.results.view", "dashboard.home.view")
def user_results(request, pk):
    """Consulta de los resultados y evaluaciones de una persona (drill-down desde Mi área)."""
    target = get_object_or_404(
        permissions.visible_users(request.user).select_related("area", "level"), pk=pk
    )
    period = _resolve_period(request)
    ctx = {
        "page_title": f"Resultados · {target.full_name}", "target": target, "period": period,
        "periods": EvaluationPeriod.objects.all(),
    }
    if period:
        ctx.update(build_results(target, period))
    return render(request, "dashboards/user_results.html", ctx)


home = requires("dashboard.home.view")(HomeView.as_view())


def _user_model():
    # Alias de módulo: varias vistas importan get_user_model localmente (sombrearía el nombre).
    return get_user_model()


class HelpView(LoginRequiredMixin, TemplateView):
    """Centro de ayuda contextual (spec 011): solo las pestañas y datos que le corresponden a cada persona."""

    template_name = "dashboards/help.html"

    def get_context_data(self, **kwargs):
        from apps.core.services import help_center

        ctx = super().get_context_data(**kwargs)
        ctx["page_title"] = "Ayuda"
        ctx["h"] = data = help_center.build(self.request.user)
        wanted = self.request.GET.get("tab")
        ctx["active_tab"] = wanted if wanted in {t["key"] for t in data["tabs"]} else data["default_tab"]
        return ctx


def _project_team_ids(project):
    """IDs de los integrantes del equipo de un proyecto: miembros ∪ owner (lead)."""
    ids = set(
        ProjectMembership.objects.filter(project=project).values_list("user_id", flat=True)
    )
    if project.owner_id:
        ids.add(project.owner_id)
    return ids


def _project_progress(period):
    """Avance de Mesa por proyecto: total del equipo, listos y pendientes.

    Equipo = miembros activos ∪ owner del proyecto (sin duplicar). "Listo" = el
    comité tiene una revisión (`MesaProjectReview`) de esa persona EN ese
    proyecto. Solo proyectos activos con al menos un integrante, ordenados por
    % ascendente (los más atrasados primero).
    """
    if not period:
        return []
    from django.contrib.auth import get_user_model
    from apps.evaluations.models import MesaProjectReview

    User = get_user_model()
    valid_ids = set(
        User.objects.filter(is_active=True, is_superuser=False).values_list("id", flat=True)
    )
    projects = {}
    teams = {}
    for p in Project.objects.filter(evaluable_q()).select_related("owner"):
        projects[p.id] = p
        ids = set()
        if p.owner_id in valid_ids:
            ids.add(p.owner_id)
        teams[p.id] = ids
    for pid, uid in (
        ProjectMembership.objects.filter(evaluable_q("project__"))
        .values_list("project_id", "user_id")
    ):
        if pid in teams and uid in valid_ids:
            teams[pid].add(uid)
    reviewed = set(
        MesaProjectReview.objects.filter(period=period).values_list("user_id", "project_id")
    )
    rows = []
    for pid, ids in teams.items():
        total = len(ids)
        if total == 0:
            continue
        listos = sum(1 for uid in ids if (uid, pid) in reviewed)
        rows.append({
            "project": projects[pid],
            "total": total,
            "listos": listos,
            "pendientes": total - listos,
            "pct": round(listos / total * 100),
        })
    rows.sort(key=lambda r: (r["pct"], r["project"].name))
    return rows


def _person_team_projects(target, period):
    """Equipos de una persona (proyectos activos donde es miembro u owner) con
    el estado de revisión de Mesa por cada uno, y el estado general derivado
    (`mesa_all_ready`: tiene equipos y todos están revisados)."""
    projects = list(
        Project.objects.filter(evaluable_q())
        .filter(Q(memberships__user=target) | Q(owner=target))
        .distinct().order_by("name")
    )
    reviewed_ids = set()
    if period and projects:
        from apps.evaluations.models import MesaProjectReview
        reviewed_ids = set(
            MesaProjectReview.objects.filter(period=period, user=target, project__in=projects)
            .values_list("project_id", flat=True)
        )
    rows = [{"project": p, "reviewed": p.id in reviewed_ids} for p in projects]
    return {
        "project_reviews": rows,
        "mesa_all_ready": bool(rows) and all(r["reviewed"] for r in rows),
    }


def _general_ready_ids(period, users):
    """IDs de las personas (de `users`) con estado 'Listo' general derivado:
    tienen al menos un equipo y todos sus equipos están revisados en Mesa."""
    if not period:
        return set()
    from apps.evaluations.models import MesaProjectReview

    team_proj = {}
    for pid, uid in (
        ProjectMembership.objects.filter(evaluable_q("project__"), user__in=users)
        .values_list("project_id", "user_id")
    ):
        team_proj.setdefault(uid, set()).add(pid)
    for pid, oid in (
        Project.objects.filter(evaluable_q(), owner__in=users).values_list("id", "owner_id")
    ):
        team_proj.setdefault(oid, set()).add(pid)
    reviewed = {}
    for uid, pid in (
        MesaProjectReview.objects.filter(period=period, user__in=users)
        .values_list("user_id", "project_id")
    ):
        reviewed.setdefault(uid, set()).add(pid)
    return {
        uid for uid, pids in team_proj.items()
        if pids and pids <= reviewed.get(uid, set())
    }


@login_required
@requires("talent_table.view", Scope.AREA)
def talent_table(request):
    """Mesa de Talento: colaboradores con su calificación general (todos, o su área según el perfil)."""

    from django.contrib.auth import get_user_model
    User = get_user_model()
    period = _open_period()

    from django.core.paginator import Paginator

    users = (
        access.users_in_scope(request.user, "talent_table.view").filter(is_active=True, is_superuser=False)
        .select_related("area", "level")
        .annotate(num_projects=Count("memberships", distinct=True))
        .order_by("full_name")
    )

    # Filtro exclusivo por proyecto: si viene ?proyecto=, la lista muestra solo
    # el equipo de ese proyecto e ignora área/nivel/búsqueda.
    selected_project = None
    proyecto_id = request.GET.get("proyecto")
    if proyecto_id:
        selected_project = (
            Project.objects.filter(evaluable_q(), pk=proyecto_id)
            .select_related("owner").first()
        )

    if selected_project:
        users = users.filter(id__in=_project_team_ids(selected_project))
        level_code = area_code = ""
        q = ""
    else:
        level_code = request.GET.get("level")
        area_code = request.GET.get("area")
        q = request.GET.get("q", "").strip()
        if level_code:
            users = users.filter(level__code=level_code)
        if area_code:
            users = users.filter(area__code=area_code)
        if q:
            users = users.filter(full_name__icontains=q)

    # Estadísticas sobre TODO el conjunto filtrado.
    finals_all = {}
    if period:
        finals_all = {f.user_id: f for f in FinalScore.objects.filter(period=period, user__in=users)}
    complete = [f for f in finals_all.values() if f.is_complete]
    excede = sum(1 for f in complete if f.band == "Excede")
    avg = None
    if complete:
        from decimal import ROUND_HALF_UP, Decimal
        total = sum(f.final_score for f in complete)
        avg = (total / len(complete)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # Paginación.
    paginator = Paginator(users, 25)
    page = paginator.get_page(request.GET.get("page"))

    evaluators_by_user = {}
    if period:
        from apps.evaluations.models import OwnershipEvaluator
        for rec in (
            OwnershipEvaluator.objects.filter(
                evaluation__period=period, evaluation__user__in=page.object_list,
            ).select_related("user", "evaluation")
        ):
            evaluators_by_user.setdefault(rec.evaluation.user_id, [])
            name = rec.user.full_name
            if name not in evaluators_by_user[rec.evaluation.user_id]:
                evaluators_by_user[rec.evaluation.user_id].append(name)

    lead_projects_by_user = {}
    for u in page.object_list:
        if u.is_lead:
            lead_projects_by_user[u.id] = list(
                ProjectMembership.objects.filter(evaluable_q("project__"), user=u)
                .order_by("project__name")
                .values_list("project__name", flat=True)
            )

    ready_ids = _general_ready_ids(period, page.object_list)

    rows = [
        {
            "user": u,
            "final": finals_all.get(u.id),
            "evaluators": evaluators_by_user.get(u.id, []),
            "lead_projects": lead_projects_by_user.get(u.id),
            "mesa_ready": u.id in ready_ids,
        }
        for u in page.object_list
    ]

    # Querystring para conservar filtros al paginar.
    params = request.GET.copy()
    params.pop("page", None)
    base_qs = params.urlencode()

    template = (
        "dashboards/_talent_table_main.html"
        if request.headers.get("HX-Request")
        else "dashboards/talent_table.html"
    )
    return render(request, template, {
        "page_title": "Mesa de Talento",
        "rows": rows,
        "page_obj": page,
        "base_qs": base_qs,
        "period": period,
        "areas": Area.objects.all(),
        "levels": SeniorityLevel.objects.all(),
        "area_filter": area_code or "",
        "level_filter": level_code or "",
        "q": q,
        "stat_total": paginator.count,
        "stat_complete": len(complete),
        "stat_excede": excede,
        "stat_avg": avg,
        "project_progress": _project_progress(period),
        "selected_project": selected_project,
    })


@login_required
@requires("current_scenario.view", Scope.AREA)
def current_scenario_board(request):
    """Tablero drag-and-drop de Escenario Actual (no es un catálogo, es un
    accionador): permite a Talento y Dirección mover colaboradores entre los
    valores de escenario actual, filtrando por área/nivel en el cliente."""

    from django.contrib.auth import get_user_model

    from apps.catalog.models import ScenarioOption
    from apps.evaluations.models import TalentSessionNote

    User = get_user_model()
    period = _resolve_period(request)
    read_only = bool(period) and period.status != EvaluationPeriod.Status.ABIERTO
    ctx = {"page_title": "Escenario Actual", "period": period, "read_only": read_only,
           "periods": EvaluationPeriod.objects.order_by("-start_date")}
    if not period:
        return render(request, "dashboards/current_scenario_board.html", ctx)

    scoped = access.users_in_scope(request.user, "current_scenario.view").filter(is_superuser=False)
    if read_only:
        # Foto del periodo: quien tenía escenario entonces, aunque hoy esté inactivo.
        scoped = scoped.filter(Q(is_active=True) | Q(talent_notes__period=period)).distinct()
    else:
        scoped = scoped.filter(is_active=True)
    users = scoped.select_related("area", "level").order_by("full_name")
    scenario_by_user = dict(
        TalentSessionNote.objects.filter(period=period, user__in=users)
        .values_list("user_id", "scenario_actual_id")
    )
    options = list(ScenarioOption.objects.filter(is_active=True).order_by("order"))
    critical_option = next((o for o in options if o.order == 1), None)
    board_options = [o for o in options if o.order != 1]

    columns = [{"key": "none", "option": None, "label": "Sin asignar", "cards": []}] + [
        {"key": str(o.pk), "option": o, "label": o.name, "cards": []} for o in board_options
    ]
    columns_by_key = {c["key"]: c for c in columns}
    critical_cards = []
    for u in users:
        scenario_id = scenario_by_user.get(u.id)
        card = {"user": u}
        if critical_option and scenario_id == critical_option.pk:
            critical_cards.append(card)
        else:
            columns_by_key.get(str(scenario_id) if scenario_id else "none", columns_by_key["none"])["cards"].append(card)

    ctx.update({
        "areas": Area.objects.filter(is_active=True).order_by("code"),
        "levels": SeniorityLevel.objects.order_by("order"),
        "columns": columns,
        "critical_option": critical_option,
        "critical_cards": critical_cards,
        "can_move": not read_only and access.has(request.user, "current_scenario.move", Scope.AREA),
    })
    return render(request, "dashboards/current_scenario_board.html", ctx)


@login_required
@require_POST
@requires("current_scenario.move", Scope.AREA)
def current_scenario_move(request, pk):
    """HTMX: mueve a una persona a otro valor de Escenario Actual (o a 'sin
    asignar' si scenario_pk viene vacío). Según `current_scenario.move` (su área / todos)."""

    from django.contrib.auth import get_user_model

    from apps.catalog.models import ScenarioOption
    from apps.evaluations.models import TalentSessionNote

    User = get_user_model()
    target = get_object_or_404(User, pk=pk, is_active=True, is_superuser=False)
    if not access.allows_person(request.user, "current_scenario.move", target):
        return HttpResponse(status=403)
    period = _open_period()
    if not period:
        return HttpResponse(status=400)

    scenario_pk = request.POST.get("scenario_pk")
    option = None
    if scenario_pk:
        option = get_object_or_404(ScenarioOption, pk=scenario_pk, is_active=True)

    note, _ = TalentSessionNote.objects.get_or_create(
        user=target, period=period,
        defaults={"created_by": request.user},
    )
    note.scenario_actual = option
    note.save(update_fields=["scenario_actual"])
    return HttpResponse(status=204)


def _pending_people(period):
    """Personas con algo pendiente en el periodo: ownership propia, Entrega de Valor
    (captura como responsable, validación como Validador) y retroalimentación.

    No incluye Impacto Arena: lo captura Talento internamente, no es una tarea
    delegada a un colaborador o lead.

    Directores y Talento nunca llenan su propia autoevaluación de Ownership (la
    app ni siquiera les muestra "Mis evaluaciones" en el menú — ver
    `context_processors.navigation`), así que quedan fuera de esa categoría
    aunque tengan membresías de proyecto.
    """
    from django.contrib.auth import get_user_model
    from django.db.models import Count, Q

    User = get_user_model()
    users = User.objects.filter(is_active=True, is_superuser=False).select_related("area", "level")

    memberships_by_user = {}
    for m in ProjectMembership.objects.filter(evaluable_q("project__")).select_related("project"):
        memberships_by_user.setdefault(m.user_id, []).append(m.project)

    own_by_project = {}
    lead_eval_info = {}
    own_evals = OwnershipEvaluation.objects.filter(period=period).annotate(
        answered_count=Count(
            "answers", filter=Q(answers__value__isnull=False) | Q(answers__is_na=True)
        )
    )
    for ev in own_evals:
        info = {"submitted": ev.is_submitted, "answered": ev.answered_count}
        if ev.project_id is None:
            lead_eval_info[ev.user_id] = info
        else:
            own_by_project[(ev.user_id, ev.project_id)] = info

    vd_by_project = {
        vd.project_id: vd for vd in ValueDeliveryEvaluation.objects.filter(period=period)
    }

    responsable_projects = {}
    validador_projects = {}
    for p in Project.objects.filter(evaluable_q()):
        if p.responsable_id:
            responsable_projects.setdefault(p.responsable_id, []).append(p)
        if p.validador_id:
            validador_projects.setdefault(p.validador_id, []).append(p)

    feedback_missing_by_user = {}
    for fr in (
        FeedbackResponsible.objects.filter(note__period=period, note__feedback_agreed=False)
        .select_related("note__user")
    ):
        feedback_missing_by_user.setdefault(fr.user_id, []).append(fr.note.user)

    def _detail(info):
        return "Con avance, falta enviar" if info and info["answered"] else "Sin iniciar"

    self_eval_ids = set(access.users_with("ownership.self.manage").values_list("pk", flat=True))
    rows = []
    for u in users:
        ownership_missing = []
        if u.id in self_eval_ids:
            if u.is_lead:
                info = lead_eval_info.get(u.id)
                if not info or not info["submitted"]:
                    ownership_missing.append({
                        "label": "Autoevaluación transversal", "detail": _detail(info),
                    })
            else:
                for project in memberships_by_user.get(u.id, []):
                    info = own_by_project.get((u.id, project.id))
                    if not info or not info["submitted"]:
                        ownership_missing.append({"label": project.name, "detail": _detail(info)})

        vd_capture_missing = []
        for project in responsable_projects.get(u.id, []):
            vd = vd_by_project.get(project.id)
            if vd is None or vd.status == ValueDeliveryEvaluation.Status.BORRADOR:
                started = vd is not None and any(
                    v is not None for v in (
                        vd.client_satisfaction, vd.deliverables, vd.time_finite, vd.time_indefinite,
                    )
                )
                detail = "Con avance, falta enviar a validación" if started else "Sin iniciar"
                vd_capture_missing.append({"label": project.name, "detail": detail})

        vd_validation_missing = []
        for project in validador_projects.get(u.id, []):
            vd = vd_by_project.get(project.id)
            if vd is not None and vd.status == ValueDeliveryEvaluation.Status.EN_VALIDACION:
                vd_validation_missing.append({"label": project.name, "detail": "Esperando su validación"})

        feedback_missing = [
            {"label": t.full_name, "detail": "Sesión sin cerrar"}
            for t in feedback_missing_by_user.get(u.id, [])
        ]

        total = (
            len(ownership_missing) + len(vd_capture_missing)
            + len(vd_validation_missing) + len(feedback_missing)
        )
        if total:
            rows.append({
                "user": u,
                "ownership_missing": ownership_missing,
                "vd_capture_missing": vd_capture_missing,
                "vd_validation_missing": vd_validation_missing,
                "feedback_missing": feedback_missing,
                "total": total,
            })

    rows.sort(key=lambda r: (-r["total"], r["user"].full_name))
    return rows


@login_required
@requires("period_progress.view")
def period_progress(request):
    """Avance de llenado del periodo (solo Talento/admin)."""

    period = _resolve_period(request)
    ctx = {"page_title": "Avance del periodo", "period": period, "periods": EvaluationPeriod.objects.all()}
    if period:
        ctx.update(period_lifecycle.pending_activity_counts(period))
        ctx["pending_rows"] = _pending_people(period)
    return render(request, "dashboards/period_progress.html", ctx)


@login_required
@requires("talent_table.view", Scope.AREA)
def talent_person(request, pk):
    """Vista de sesión de Mesa de Talento para una persona (según `talent_table.view`)."""

    from django.contrib.auth import get_user_model
    from apps.evaluations.models import TalentSessionNote
    from apps.catalog.models import ScenarioOption

    User = get_user_model()
    target = get_object_or_404(User, pk=pk, is_active=True, is_superuser=False)
    if not permissions.can_view_talent_person(request.user, target):
        return render(request, "errors/403.html", {
            "titulo": "Fuera de tu alcance",
            "mensaje": "Tu perfil solo te permite ver la Mesa de Talento de tu área.",
        }, status=403)
    period = _resolve_period(request)

    ctx = {
        "page_title": f"Mesa de Talento · {target.full_name}",
        "target": target,
        "period": period,
        "periods": EvaluationPeriod.objects.all(),
        "read_only": bool(period and period.is_closed),
        "can_edit_mesa": permissions.can_edit_talent_person(request.user, target),
        "can_assign_feedback": access.allows_person(request.user, "talent_table.assign_feedback", target),
    }
    if period:
        ctx.update(build_results(target, period))

        # En Mesa de Talento se muestran TODAS las evaluaciones del periodo,
        # no solo las cerradas (Talento necesita ver los comentarios en vivo).
        from apps.evaluations.models import OwnershipEvaluation
        ctx["feedback"] = list(
            OwnershipEvaluation.objects.filter(user=target, period=period)
            .select_related("project")
            .order_by("project__name")
        )

        # Igual para Entrega de Valor: aquí se ven los comentarios aunque el
        # proyecto siga en Borrador/En validación, no solo cuando ya está Validada.
        from apps.evaluations.models import ValueDeliveryEvaluation
        project_ids = [row["project"].id for row in ctx["projects"] if row["project"]]
        vd_by_project = {
            vd.project_id: vd
            for vd in ValueDeliveryEvaluation.objects.filter(period=period, project_id__in=project_ids)
            .select_related("evaluator")
        }
        ctx["vd_comment_rows"] = [
            {"project": row["project"], "vd_comments": vd_by_project[row["project"].id].comments,
             "vd_evaluator": vd_by_project[row["project"].id].evaluator}
            for row in ctx["projects"]
            if row["project"] and row["project"].id in vd_by_project and vd_by_project[row["project"].id].comments
        ]

        if period.is_closed:
            # No se crea una nota nueva en un periodo Cerrado (FR-009): si nunca
            # se capturó, simplemente no hay nada que consultar históricamente.
            note = TalentSessionNote.objects.filter(user=target, period=period).first()
        else:
            note, _ = TalentSessionNote.objects.get_or_create(
                user=target, period=period,
                defaults={"created_by": request.user},
            )
        if note is None:
            return render(request, "dashboards/talent_person.html", ctx)
        scenario_options = ScenarioOption.objects.filter(is_active=True)
        responsables = list(note.responsables.select_related("user__area").order_by("-is_primary", "user__full_name"))
        primary = next((r for r in responsables if r.is_primary), None)
        secondaries = [r for r in responsables if not r.is_primary]
        all_users = access.assignable_users("assign.feedback_responsable").exclude(
            pk__in=[r.user_id for r in responsables]
        ).order_by("full_name")
        ctx.update({
            "note": note,
            "scenario_options": scenario_options,
            "escenarios_ctx": [
                ("actual", "Escenario Actual", {note.scenario_actual_id} if note.scenario_actual_id else set()),
                ("s1", "Escenario S+1", set(note.scenario_s1.values_list("pk", flat=True))),
                ("s2", "Escenario S+2", set(note.scenario_s2.values_list("pk", flat=True))),
            ],
            "primary": primary,
            "secondaries": secondaries,
            "all_users": all_users,
        })
        ctx.update(_person_team_projects(target, period))
    return render(request, "dashboards/talent_person.html", ctx)


@login_required
@require_POST
@requires("talent_table.edit", Scope.AREA)
def talent_note_autosave(request, pk):
    """Guarda fortalezas/oportunidades/comentarios de la nota de Mesa de Talento (JSON). Solo Talento."""
    if not access.allows_person(request.user, "talent_table.edit", get_object_or_404(_user_model(), pk=pk)):
        return JsonResponse({"ok": False, "error": "No autorizado."}, status=403)

    from django.contrib.auth import get_user_model
    from apps.evaluations.models import TalentSessionNote

    User = get_user_model()
    target = get_object_or_404(User, pk=pk, is_active=True)
    period = _open_period()
    if not period:
        return JsonResponse({"ok": False, "error": "No hay periodo abierto."}, status=400)

    payload = json.loads(request.body or "{}")
    note, _ = TalentSessionNote.objects.get_or_create(
        user=target, period=period,
        defaults={"created_by": request.user},
    )
    field = payload.get("field")
    value = (payload.get("value") or "").strip()
    if field == "fortalezas":
        note.fortalezas = value
        note.save(update_fields=["fortalezas", "updated_at"])
    elif field == "oportunidades":
        note.oportunidades = value
        note.save(update_fields=["oportunidades", "updated_at"])
    elif field == "comentarios":
        note.comentarios = value
        note.save(update_fields=["comentarios", "updated_at"])
    else:
        return JsonResponse({"ok": False, "error": "Campo inválido."}, status=400)
    return JsonResponse({"ok": True})


@login_required
@require_POST
@requires("talent_table.edit", Scope.AREA)
def talent_scenario_toggle(request, pk, tipo):
    """Activa/desactiva una opción de escenario en la nota (HTMX). Solo Talento."""
    if not access.allows_person(request.user, "talent_table.edit", get_object_or_404(_user_model(), pk=pk)):
        return HttpResponse(status=403)

    from django.contrib.auth import get_user_model
    from apps.evaluations.models import TalentSessionNote
    from apps.catalog.models import ScenarioOption

    User = get_user_model()
    target = get_object_or_404(User, pk=pk, is_active=True)
    period = _open_period()
    if not period:
        return HttpResponse(status=400)

    option = get_object_or_404(ScenarioOption, pk=request.POST.get("option_pk"))
    note, _ = TalentSessionNote.objects.get_or_create(
        user=target, period=period,
        defaults={"created_by": request.user},
    )

    if tipo == "actual":
        # Escenario Actual es de selección única (FK): seleccionar reemplaza,
        # no hay toggle posible desde un <input type="radio">.
        note.scenario_actual = option
        note.save(update_fields=["scenario_actual"])
        return HttpResponse(status=200)

    scenario_map = {"s1": note.scenario_s1, "s2": note.scenario_s2}
    m2m = scenario_map.get(tipo)
    if m2m is None:
        return HttpResponse(status=400)

    if m2m.filter(pk=option.pk).exists():
        m2m.remove(option)
    else:
        m2m.add(option)
    return HttpResponse(status=200)


@login_required
@require_POST
@requires("talent_table.edit", Scope.AREA)
def talent_mesa_project_toggle(request, pk, project_id):
    """Marca/desmarca 'revisado en Mesa' para (persona, proyecto) (HTMX). Solo Talento.

    El estado 'Listo' general de la persona se deriva de tener todos sus
    equipos revisados; aquí solo se alterna la revisión de un proyecto.
    """
    if not access.allows_person(request.user, "talent_table.edit", get_object_or_404(_user_model(), pk=pk)):
        return HttpResponse(status=403)

    from django.contrib.auth import get_user_model
    from apps.evaluations.models import MesaProjectReview

    User = get_user_model()
    target = get_object_or_404(User, pk=pk, is_active=True)
    project = get_object_or_404(Project.objects.filter(evaluable_q()), pk=project_id)
    period = _open_period()
    if not period:
        return HttpResponse(status=400)

    # La persona debe pertenecer al equipo del proyecto (miembro u owner).
    if target.id not in _project_team_ids(project):
        return HttpResponse(status=400)

    review = MesaProjectReview.objects.filter(
        period=period, user=target, project=project,
    ).first()
    if review:
        review.delete()
    else:
        MesaProjectReview.objects.create(
            period=period, user=target, project=project, reviewed_by=request.user,
        )

    ctx = {"target": target}
    ctx.update(_person_team_projects(target, period))
    return render(request, "dashboards/_mesa_review_block.html", ctx)


@login_required
@require_POST
@requires("talent_table.assign_feedback", Scope.AREA)
def talent_responsable_add(request, pk):
    """Agrega un responsable de retroalimentación (HTMX). Solo Talento."""
    if not access.allows_person(request.user, "talent_table.assign_feedback", get_object_or_404(_user_model(), pk=pk)):
        return HttpResponse(status=403)

    from django.contrib.auth import get_user_model
    from apps.evaluations.models import TalentSessionNote, FeedbackResponsible

    User = get_user_model()
    target = get_object_or_404(User, pk=pk, is_active=True)
    period = _open_period()
    if not period:
        return HttpResponse(status=400)

    note, _ = TalentSessionNote.objects.get_or_create(
        user=target, period=period,
        defaults={"created_by": request.user},
    )
    is_primary = request.POST.get("is_primary") == "1"
    new_user = get_object_or_404(User, pk=request.POST.get("user_id"), is_active=True)

    if not note.responsables.filter(user=new_user).exists():
        if is_primary:
            note.responsables.filter(is_primary=True).update(is_primary=False)
        FeedbackResponsible.objects.create(note=note, user=new_user, is_primary=is_primary)

    return _responsables_fragment(request, note, target)


@login_required
@require_POST
@requires("talent_table.assign_feedback", Scope.AREA)
def talent_responsable_remove(request, pk, rid):
    """Quita un responsable de retroalimentación (HTMX). Solo Talento."""
    if not access.allows_person(request.user, "talent_table.assign_feedback", get_object_or_404(_user_model(), pk=pk)):
        return HttpResponse(status=403)

    from django.contrib.auth import get_user_model
    from apps.evaluations.models import TalentSessionNote, FeedbackResponsible

    User = get_user_model()
    target = get_object_or_404(User, pk=pk, is_active=True)
    period = _open_period()
    note = get_object_or_404(TalentSessionNote, user=target, period=period)
    FeedbackResponsible.objects.filter(pk=rid, note=note).delete()
    return _responsables_fragment(request, note, target)


# --- Retroalimentación (responsables de retroalimentación) -----------------

def _project_names(user):
    """Nombres de los proyectos activos donde `user` es miembro u owner."""
    return list(
        Project.objects.filter(evaluable_q())
        .filter(Q(memberships__user=user) | Q(owner=user))
        .distinct().order_by("name").values_list("name", flat=True)
    )


def _feedback_card(note, responsables, final, viewer_role, can_reopen, *, period=None):
    """Tarjeta unificada de sesión de retroalimentación (se usa en las 4 secciones
    de `feedback_session_list`: doy como principal, asisto como secundario, recibo,
    y —para Talento/superusuario— todas)."""
    givers = sorted(responsables, key=lambda r: (not r.is_primary, r.user.full_name))
    read_only = bool(period and period.is_closed)
    return {
        "note": note,
        "target": note.user,
        "final": final,
        "projects": _project_names(note.user),
        "givers": givers,
        "viewer_role": viewer_role,
        "can_reopen": can_reopen and not read_only,
        "read_only": read_only,
        "period": period,
    }


@login_required
@requires("feedback.view", Scope.ASIGNADO)
def feedback_session_list(request):
    """Retroalimentación: 3 secciones dinámicas según tu relación con cada nota —
    doy como principal, asisto como secundario, y recibo (tu propia nota)— más una
    4ª sección "Todas" exclusiva para Talento/superusuario, con el resto de las
    retroalimentaciones del periodo (RN: perfil de superusuario de Talento ve y
    opera sobre absolutamente todo)."""
    from apps.evaluations.models import TalentSessionNote

    period = _resolve_period(request)
    ctx = {
        "page_title": "Retroalimentación", "period": period,
        "periods": EvaluationPeriod.objects.all(),
        "primary_cards": [], "secondary_cards": [], "own_cards": [], "all_cards": [],
    }
    if not period:
        return render(request, "dashboards/feedback_session_list.html", ctx)

    given_notes = list(
        TalentSessionNote.objects.filter(period=period, responsables__user=request.user)
        .select_related("user__area", "user__level")
        .prefetch_related("responsables__user")
        .distinct()
    )
    own_note = (
        TalentSessionNote.objects.filter(period=period, user=request.user)
        .select_related("user__area", "user__level")
        .prefetch_related("responsables__user")
        .first()
    )

    target_ids = {n.user_id for n in given_notes}
    if own_note:
        target_ids.add(own_note.user_id)
    finals = {f.user_id: f for f in FinalScore.objects.filter(period=period, user_id__in=target_ids)}

    for note in given_notes:
        responsables = list(note.responsables.all())
        viewer_record = next((r for r in responsables if r.user_id == request.user.pk), None)
        is_primary = bool(viewer_record and viewer_record.is_primary)
        can_reopen = permissions.can_edit_feedback_session(request.user, note)
        card = _feedback_card(note, responsables, finals.get(note.user_id),
                               "Principal" if is_primary else "Secundario", can_reopen, period=period)
        (ctx["primary_cards"] if is_primary else ctx["secondary_cards"]).append(card)

    if own_note:
        ctx["own_cards"].append(
            _feedback_card(
                own_note, list(own_note.responsables.all()), finals.get(own_note.user_id), "Receptor",
                permissions.can_edit_feedback_session(request.user, own_note), period=period,
            )
        )

    ctx["primary_cards"].sort(key=lambda c: c["target"].full_name)
    ctx["secondary_cards"].sort(key=lambda c: c["target"].full_name)

    if permissions.sees_all_feedback(request.user):
        seen_note_ids = {note.pk for note in given_notes}
        if own_note:
            seen_note_ids.add(own_note.pk)
        other_notes = list(
            TalentSessionNote.objects.filter(period=period)
            .exclude(pk__in=seen_note_ids)
            .select_related("user__area", "user__level")
            .prefetch_related("responsables__user")
        )
        other_finals = {
            f.user_id: f for f in FinalScore.objects.filter(
                period=period, user_id__in={n.user_id for n in other_notes}
            )
        }
        ctx["all_cards"] = [
            _feedback_card(n, list(n.responsables.all()), other_finals.get(n.user_id), "Talento", True, period=period)
            for n in other_notes
        ]
        ctx["all_cards"].sort(key=lambda c: c["target"].full_name)

    return render(request, "dashboards/feedback_session_list.html", ctx)


@login_required
@requires("feedback.view", Scope.ASIGNADO)
def feedback_session_detail(request, pk):
    """Pantalla de Retroalimentación de Mesa de Talento: la llena el responsable asignado."""
    from django.contrib.auth import get_user_model
    from apps.evaluations.models import OwnershipEvaluator, TalentSessionNote

    User = get_user_model()
    period = _resolve_period(request)
    if not period:
        messages.error(request, "No hay un periodo abierto en este momento.")
        return redirect("dashboards:feedback_session_list")

    target = get_object_or_404(User, pk=pk, is_active=True)
    note = get_object_or_404(
        TalentSessionNote.objects.select_related("user"), user=target, period=period
    )
    if not permissions.can_view_feedback_session(request.user, note):
        return render(request, "errors/403.html", {
            "titulo": "No puedes ver esta retroalimentación",
            "mensaje": "Esta pantalla es solo para quien esté asignado como responsable "
            "de retroalimentación de esta persona en Mesa de Talento, o para la propia "
            "persona a la que corresponde.",
        }, status=403)

    # Con el periodo Cerrado (histórico), la nota es de solo lectura salvo la
    # excepción auditada de Talento/superusuario (FR-006/FR-007).
    can_correct_closed = period.is_closed and permissions.is_period_correction_allowed(request.user)
    can_edit = permissions.can_edit_feedback_session(request.user, note) and (
        not period.is_closed or can_correct_closed
    )

    def _back(next_url=None):
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(next_url)
        url = reverse("dashboards:feedback_session_detail", kwargs={"pk": target.pk})
        if period.is_closed:
            url = f"{url}?periodo={period.pk}"
        return redirect(url)

    if request.method == "POST":
        if not can_edit:
            return HttpResponse(status=403)
        try:
            period_lifecycle.assert_record_editable(note, request.user, request.POST.get("reason"))
        except (PermissionDenied, ValidationError) as e:
            messages.error(request, str(e))
            return _back()
        action = request.POST.get("action", "save")

        if action == "reopen":
            # `can_edit` ya garantiza responsable asignado o Talento/superusuario
            # (chequeado arriba); reabrir usa el mismo alcance de permiso que
            # editar/cerrar, sin restricción adicional.
            note.feedback_agreed = False
            note.feedback_agreed_at = None
            note.feedback_agreed_by = None
            note.save(update_fields=["feedback_agreed", "feedback_agreed_at", "feedback_agreed_by", "updated_at"])
            messages.success(request, f"Reabriste la retroalimentación de {target.full_name}.")
            return _back(request.POST.get("next"))

        if note.feedback_agreed:
            messages.error(request, "Esta retroalimentación ya está acordada y cerrada; no puede editarse.")
            return _back()

        if action == "agree":
            from django.utils import timezone
            note.feedback_agreed = True
            note.feedback_agreed_at = timezone.now()
            note.feedback_agreed_by = request.user
            note.save(update_fields=["feedback_agreed", "feedback_agreed_at", "feedback_agreed_by", "updated_at"])
            messages.success(request, f"Marcaste como acordada la retroalimentación de {target.full_name}. Queda cerrada.")
            return _back()

        fields = [
            "objetivo_desarrollo_1", "objetivo_desarrollo_2", "objetivo_desarrollo_3",
            "expectativas_profesionales", "expectativas_personales", "comentarios_adicionales",
        ]
        for field in fields:
            setattr(note, field, request.POST.get(field, "").strip())
        note.save(update_fields=fields + ["updated_at"])
        messages.success(request, f"Guardaste la retroalimentación de {target.full_name}.")
        return _back()

    results = build_results(target, period)
    evaluators = list(
        OwnershipEvaluator.objects.filter(evaluation__user=target, evaluation__period=period)
        .select_related("user").order_by("-is_primary", "user__full_name")
    )

    return render(request, "dashboards/feedback_session_detail.html", {
        "page_title": f"Retroalimentación · {target.full_name}",
        "target": target,
        "note": note,
        "period": period,
        "final": results["final"],
        "weight": results["weight"],
        "evaluators": evaluators,
        "scenario_actual": [note.scenario_actual] if note.scenario_actual_id else [],
        "can_reopen": note.feedback_agreed and can_edit,
        "can_edit": can_edit,
        "can_correct_closed": can_correct_closed,
    })


def _responsables_fragment(request, note, target):
    """Renderiza el fragmento HTMX de la lista de responsables."""
    from django.contrib.auth import get_user_model
    from django.template.loader import render_to_string

    User = get_user_model()
    responsables = list(note.responsables.select_related("user__area").order_by("-is_primary", "user__full_name"))
    primary = next((r for r in responsables if r.is_primary), None)
    secondaries = [r for r in responsables if not r.is_primary]
    all_users = access.assignable_users("assign.feedback_responsable").exclude(
        pk__in=[r.user_id for r in responsables]
    ).order_by("full_name")
    html = render_to_string("dashboards/_responsables_widget.html", {
        "note": note,
        "target": target,
        "primary": primary,
        "secondaries": secondaries,
        "all_users": all_users,
        "request": request,
    })
    return HttpResponse(html)


@login_required
@requires("people.results.export", Scope.AREA)
def export_scores_xlsx(request):
    """Exporta a XLSX las calificaciones y escenarios de Mesa de Talento del periodo
    abierto, para los colaboradores visibles del viewer."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    from apps.evaluations.models import TalentSessionNote

    period = _open_period()
    users = access.users_in_scope(request.user, "people.results.export").select_related("area", "level")
    finals = {}
    notes = {}
    if period:
        finals = {f.user_id: f for f in FinalScore.objects.filter(period=period, user__in=users)}
        notes = {
            n.user_id: n for n in
            TalentSessionNote.objects.filter(period=period, user__in=users)
            .select_related("scenario_actual")
            .prefetch_related("scenario_s1", "scenario_s2")
        }

    headers = [
        "Colaborador", "Correo", "Área", "Nivel",
        "Ownership", "Entrega de Valor", "Impacto Arena", "Final", "Banda", "Completa",
        "Escenario Actual", "Escenario S+1", "Escenario S+2",
    ]
    wb = Workbook()
    ws = wb.active
    ws.title = "Calificaciones"
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for u in users:
        f = finals.get(u.id)
        note = notes.get(u.id)
        ws.append([
            u.full_name, u.email,
            u.area.name if u.area else "",
            u.level.name if u.level else "",
            float(f.ownership_score) if f and f.ownership_score is not None else None,
            float(f.value_delivery_score) if f and f.value_delivery_score is not None else None,
            float(f.arena_impact_score) if f and f.arena_impact_score is not None else None,
            float(f.final_score) if f and f.final_score is not None else None,
            f.band if f else "",
            "Sí" if (f and f.is_complete) else "No",
            note.scenario_actual.order if note and note.scenario_actual_id else None,
            ", ".join(str(o.order) for o in note.scenario_s1.all()) if note else "",
            ", ".join(str(o.order) for o in note.scenario_s2.all()) if note else "",
        ])

    for i, header in enumerate(headers, start=1):
        ws.column_dimensions[get_column_letter(i)].width = max(14, len(header) + 4)

    period_name = period.name if period else "sin-periodo"
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="calificaciones_{period_name}.xlsx"'
    wb.save(response)
    return response
