"""Criterios de Arena Learn por semestre (spec 014): CRUD con un solo criterio por periodo, solo Talento."""

import json

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.access.decorators import requires
from apps.arena_impact import forms as f
from apps.arena_impact.models import LearnCondition, LearnCriteria, LearnRule
from apps.catalog.models import EvaluationPeriod
from apps.core.services import arena_learn_scoring as learn

LEARN = "arena_learn.manage"


def _toast(response, message, variant="success", **extra):
    response["HX-Trigger"] = json.dumps({"toast": {"message": message, "variant": variant}, **extra})
    return response


def _criteria_qs():
    return (LearnCriteria.objects.select_related("period")
            .prefetch_related("rules__conditions__tag", "rules__conditions__course"))


def _decorate(criteria, cond_forms=None):
    """Textos, ids y formularios listos para la plantilla (la plantilla no arma strings)."""
    criteria.editable = criteria.period.status != "CERRADO"
    for rule in criteria.rules.all():
        rule.cf = (cond_forms or {}).get(rule.pk) or f.LearnConditionForm(prefix=f"r{rule.pk}")
        rule.target = f"#learn-rule-{rule.pk}"
        rule.confirm_id = f"del-rule-{rule.pk}"
        rule.delete_url = reverse("arena_impact:learn_rule_delete", args=[rule.pk])
        rule.cond_url = reverse("arena_impact:learn_condition_add", args=[rule.pk])
        for c in rule.conditions.all():
            c.text = learn.describe(c)
            c.confirm_id = f"del-cond-{c.pk}"
            c.target = f"#learn-cond-{c.pk}"
            c.delete_url = reverse("arena_impact:learn_condition_delete", args=[c.pk])
    return criteria


def _summary(criteria):
    """«4: 1 certificación · 3: 1 curso»: una pill por regla para el índice."""
    out = []
    for rule in criteria.rules.all():
        text = " y ".join(learn.describe(c).replace("Al menos ", "≥ ") for c in rule.conditions.all()) or "sin condiciones"
        out.append({"grade": rule.grade, "text": text})
    return out


def _rows(request):
    q, state = request.GET.get("q", "").strip(), request.GET.get("state", "").strip()
    qs = _criteria_qs().order_by("-period__start_date")
    if state:
        qs = qs.filter(period__status=state)
    for token in q.split():
        qs = qs.filter(Q(period__name__icontains=token) | Q(note__icontains=token))
    rows = list(qs)
    for c in rows:
        c.editable = c.period.status != "CERRADO"
        c.summary = _summary(c)
    return rows, q, state


def _drawer(request, criteria, *, form=None, rule_form=None, cond_forms=None, toast=None):
    criteria = _decorate(_criteria_qs().get(pk=criteria.pk), cond_forms)
    ctx = {"criteria": criteria, "period": criteria.period,
           "form": form or f.LearnCriteriaForm(initial={"base_grade": criteria.base_grade, "note": criteria.note}),
           "rule_form": rule_form or f.LearnRuleForm(), "cond_forms": cond_forms or {},
           "readonly": not criteria.editable,
           "save_url": reverse("arena_impact:learn_save", args=[criteria.pk]),
           "rule_url": reverse("arena_impact:learn_rule_add", args=[criteria.pk])}
    resp = render(request, "arena_impact/_learn_drawer.html", ctx)
    return _toast(resp, *toast, **{"learn-changed": True}) if toast else resp


@login_required
@requires(LEARN)
def learn_index(request):
    rows, q, state = _rows(request)
    without = EvaluationPeriod.objects.exclude(pk__in=LearnCriteria.objects.values("period_id")).exists()
    return render(request, "arena_impact/learn.html", {
        "page_title": "Criterios de Arena Learn", "rows": rows, "q": q, "state": state, "can_create": without,
        "state_options": list(EvaluationPeriod.Status.choices),
        "clear_url": reverse("arena_impact:learn") if (q or state) else ""})


@login_required
@requires(LEARN)
def learn_edit(request, pk):
    return _drawer(request, get_object_or_404(LearnCriteria, pk=pk))


@login_required
@requires(LEARN)
def learn_new(request):
    available = EvaluationPeriod.objects.exclude(pk__in=LearnCriteria.objects.values("period_id")).order_by("-start_date")
    form = f.LearnCriteriaNewForm(request.POST or None, available=available)
    if request.method == "POST" and form.is_valid():
        criteria = learn.create_criteria(form.cleaned_data["period"], user=request.user)
        return _drawer(request, criteria, toast=(
            f"Creaste los criterios de {criteria.period.name}. Define cuándo se obtiene cada calificación.", "success"))
    return render(request, "arena_impact/_learn_new_form.html", {"form": form})


def _guard(criteria):
    if criteria.period.status == "CERRADO":
        resp = HttpResponse("", status=403)
        resp["HX-Reswap"] = "none"
        return _toast(resp, "Los criterios de un periodo cerrado son de solo lectura.", "error")
    return None


@login_required
@require_POST
@requires(LEARN)
def learn_save(request, pk):
    """Guardado automático de la calificación base y la nota."""
    criteria = get_object_or_404(LearnCriteria.objects.select_related("period"), pk=pk)
    if (blocked := _guard(criteria)):
        return blocked
    form = f.LearnCriteriaForm(request.POST)
    if not form.is_valid():
        return _drawer(request, criteria, form=form)
    learn.update_criteria(criteria, base_grade=form.cleaned_data["base_grade"], note=form.cleaned_data["note"])
    resp = HttpResponse("")
    resp["HX-Reswap"] = "none"
    return _toast(resp, "Guardado.", "success")


@login_required
@require_POST
@requires(LEARN)
def learn_rule_add(request, pk):
    criteria = get_object_or_404(LearnCriteria.objects.select_related("period"), pk=pk)
    if (blocked := _guard(criteria)):
        return blocked
    form = f.LearnRuleForm(request.POST)
    if not form.is_valid():
        return _drawer(request, criteria, rule_form=form)
    learn.add_rule(criteria, grade=form.cleaned_data["grade"])
    return _drawer(request, criteria, toast=("Agregaste la regla. Ahora añade sus condiciones.", "success"))


@login_required
@require_POST
@requires(LEARN)
def learn_rule_delete(request, pk):
    rule = get_object_or_404(LearnRule.objects.select_related("criteria__period"), pk=pk)
    if (blocked := _guard(rule.criteria)):
        return blocked
    learn.remove_rule(rule)
    return _toast(HttpResponse(""), "Eliminaste la regla.", "success", **{"learn-changed": True})


@login_required
@require_POST
@requires(LEARN)
def learn_condition_add(request, pk):
    rule = get_object_or_404(LearnRule.objects.select_related("criteria__period"), pk=pk)
    if (blocked := _guard(rule.criteria)):
        return blocked
    form = f.LearnConditionForm(request.POST, prefix=f"r{rule.pk}")
    if not form.is_valid():
        return _drawer(request, rule.criteria, cond_forms={rule.pk: form})
    data = form.cleaned_data
    learn.add_condition(rule, metric=data["metric"], minimum=data["minimum"], kind=data["kind"],
                        tag=data["tag"], course=data["course"])
    return _drawer(request, rule.criteria, toast=("Agregaste la condición.", "success"))


@login_required
@require_POST
@requires(LEARN)
def learn_condition_delete(request, pk):
    cond = get_object_or_404(LearnCondition.objects.select_related("rule__criteria__period"), pk=pk)
    if (blocked := _guard(cond.rule.criteria)):
        return blocked
    learn.remove_condition(cond)
    return _toast(HttpResponse(""), "Eliminaste la condición.", "success", **{"learn-changed": True})
