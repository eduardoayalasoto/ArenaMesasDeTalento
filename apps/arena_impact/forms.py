"""Formularios de Impacto Arena (spec 012). Todo POST pasa por un Form."""

from django import forms
from django.contrib.auth import get_user_model

from apps.arena_impact.models import JustificationItem, MeetingSession, SessionOutcome
from apps.catalog.models import Department, EvaluationPeriod, Project
from apps.core.forms import field_classes
from apps.core.services import arena_attendance_params as ap

User = get_user_model()

STATE_CHOICES = SessionOutcome.State.choices


def _style(form):
    for name, f in form.fields.items():
        w = f.widget
        if isinstance(w, forms.CheckboxInput):
            w.attrs["class"] = field_classes(form[name], "checkbox")
        elif isinstance(w, (forms.Select, forms.SelectMultiple)):
            w.attrs["class"] = field_classes(form[name], "select", "w-full")
        elif isinstance(w, forms.Textarea):
            w.attrs["class"] = field_classes(form[name], "textarea", "w-full")
        elif isinstance(w, forms.ClearableFileInput):
            w.attrs["class"] = field_classes(form[name], "file-input", "w-full")
        else:
            w.attrs["class"] = field_classes(form[name], "input", "w-full")


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(d, initial) for d in data]
        return [single(data, initial)]


class UploadForm(forms.Form):
    files = MultipleFileField(label="Archivos .md (asistencia y/o justificaciones)")

    def clean_files(self):
        files = self.cleaned_data["files"]
        if not 1 <= len(files) <= 2:
            raise forms.ValidationError("Sube uno o dos archivos .md.")
        return files


class MatrixFilterForm(forms.Form):
    period = forms.ModelChoiceField(EvaluationPeriod.objects.all(), required=False, label="Periodo")
    department = forms.ModelChoiceField(Department.objects.all(), required=False, label="Área")
    project = forms.ModelChoiceField(Project.objects.filter(is_active=True), required=False, label="Equipo (proyecto)")
    q = forms.CharField(required=False, label="Persona")
    state = forms.ChoiceField(choices=[("", "Todos los estados")] + STATE_CHOICES, required=False, label="Estado")
    reason = forms.ChoiceField(choices=[("", "Todos los motivos")] + JustificationItem.Reason.choices,
                               required=False, label="Motivo")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].empty_label = "Todas las áreas"
        self.fields["project"].empty_label = "Todos los equipos"
        self.fields["period"].empty_label = "Periodo"
        self.fields["q"].widget.attrs["placeholder"] = "Buscar persona…"
        for field in self.fields.values():
            field.widget.attrs["aria-label"] = field.label
        _style(self)


class OverrideForm(forms.Form):
    state = forms.ChoiceField(choices=[("", "Quitar ajuste")] + STATE_CHOICES, required=False, label="Estado")
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False, label="Motivo del ajuste")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    def clean(self):
        data = super().clean()
        if data.get("state") and not (data.get("reason") or "").strip():
            self.add_error("reason", "El motivo es obligatorio para ajustar una celda.")
        return data


class NameAssignForm(forms.Form):
    action = forms.ChoiceField(choices=[("assign", "Asignar"), ("external", "Externo")])
    user = forms.ModelChoiceField(User.objects.filter(is_active=True).order_by("full_name"), required=False,
                                  label="Colaborador")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].empty_label = "Elige a la persona…"
        _style(self)

    def clean(self):
        data = super().clean()
        if data.get("action") == "assign" and not data.get("user"):
            self.add_error("user", "Elige a la persona.")
        return data


class NoticeDecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=[("accept", "Aceptar"), ("reject", "Rechazar")])
    note = forms.CharField(required=False, max_length=400, label="Nota")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class SessionStateForm(forms.Form):
    state = forms.ChoiceField(choices=[("HELD", "Realizada"), ("CANCELLED", "Cancelada")], label="Estado")
    note = forms.CharField(required=False, max_length=400, label="Nota")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class ManualNoticeForm(forms.Form):
    user = forms.ModelChoiceField(User.objects.filter(is_active=True).order_by("full_name"), label="Persona")
    session = forms.ModelChoiceField(MeetingSession.objects.filter(state__in=["HELD", "PENDING_REVIEW"]), label="Sesión")
    kind = forms.ChoiceField(choices=JustificationItem.Kind.choices, label="Tipo")
    reason = forms.ChoiceField(choices=JustificationItem.Reason.choices, label="Motivo")
    note = forms.CharField(required=False, max_length=400, label="Nota")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


REASONS = JustificationItem.Reason.choices


class ParametersForm(forms.Form):
    present_threshold_pct = forms.DecimalField(label="Permanencia mínima para PRESENTE (%)", min_value=0, max_value=100)
    absent_threshold_pct = forms.DecimalField(label="Por debajo de esto es FALTA (%)", min_value=0, max_value=100)
    partial_credit = forms.DecimalField(label="Crédito de un PARCIAL sin justificar (0–1)", min_value=0, max_value=1)
    reference = forms.ChoiceField(label="Duración de referencia", choices=[
        ("max_presence", "Mayor permanencia registrada (robusta a caídas)"),
        ("session", "Duración de la sesión del archivo"),
        ("scheduled", "Duración programada de la serie")])
    series_window_min = forms.IntegerField(label="Ventana de inicio de la serie (min)", min_value=0)
    min_session_min = forms.IntegerField(label="Duración mínima de una sesión (min)", min_value=0)
    min_attendees = forms.IntegerField(label="Asistentes mínimos de una sesión", min_value=0)
    notice_margin_min = forms.IntegerField(label="Margen para avisar tras la hora de inicio (min)", min_value=0)
    missing_sent_at = forms.ChoiceField(label="Aviso sin hora de envío", choices=[
        ("count_unverified", "Contar, marcado «plazo sin verificar»"), ("to_confirm", "Dejar por confirmar"),
        ("reject", "No contar")])
    justified_treatment = forms.ChoiceField(label="Tratamiento de las justificadas", choices=[
        ("neutral", "Neutral (salen del denominador)"), ("counts_as_attendance", "Cuentan como asistencia")])
    third_party_justification = forms.ChoiceField(label="Avisos a nombre de otra persona", choices=[
        ("leaders_only", "Solo líderes, owners y Directores"), ("anyone", "Cualquiera"),
        ("always_confirm", "Siempre por confirmar")])
    excluded_user_ids = forms.ModelMultipleChoiceField(
        User.objects.filter(is_active=True).order_by("full_name"), required=False,
        label="Cuentas excluidas (técnicas o de prueba)")
    score_method = forms.ChoiceField(label="Método de calificación sugerida", choices=[
        ("linear", "Lineal: 1 + 3 × tasa"), ("bands", "Bandas editables")])
    bands = forms.CharField(
        required=False, label="Bandas (tasa mínima:calificación, separadas por coma)",
        help_text="Ejemplo: 0:1, 0.5:2, 0.75:3, 0.9:4. Solo aplica con el método por bandas.")
    min_sessions = forms.IntegerField(label="Sesiones mínimas para no avisar «muestra pequeña»", min_value=0)
    min_ai_confidence = forms.DecimalField(label="Confianza mínima de la IA (0–1)", min_value=0, max_value=1)
    purge_files_on_close = forms.BooleanField(required=False, label="Borrar el texto crudo al cerrar el periodo")
    note = forms.CharField(required=False, max_length=300, label="Motivo del cambio")
    # IA (clave cifrada, solo escritura)
    ai_model = forms.CharField(required=False, max_length=80, label="Modelo de IA")
    ai_api_key = forms.CharField(required=False, widget=forms.PasswordInput(render_value=False, attrs={
        "autocomplete": "off"}), label="Clave de API de Anthropic",
        help_text="Se guarda cifrada y nunca se vuelve a mostrar. Déjala vacía para conservar la actual.")
    ai_clear_key = forms.BooleanField(required=False, label="Quitar la clave guardada en el panel")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key, label in REASONS:
            self.fields[f"reason_{key}"] = forms.BooleanField(required=False, label=f"{label} justifica")
        _style(self)

    @classmethod
    def initial_from(cls, params, ai_status) -> dict:
        data = dict(params)
        data["bands"] = ", ".join(f"{a:g}:{b:g}" for a, b in params["bands"])
        data["ai_model"] = ai_status["model"] if ai_status["model"] != ai_status["env_model"] else ""
        for key, _label in REASONS:
            data[f"reason_{key}"] = params["reasons"].get(key, {}).get("justifies", True)
        return data

    def clean_bands(self):
        raw = self.cleaned_data.get("bands", "").strip()
        out = []
        for part in [p for p in raw.split(",") if p.strip()]:
            try:
                a, b = part.split(":")
                out.append([float(a), float(b)])
            except ValueError as exc:
                raise forms.ValidationError("Formato de bandas inválido (usa tasa:calificación).") from exc
        return out

    def to_values(self, base: dict) -> dict:
        """Valores de parámetros (sin la parte de IA) mezclados sobre la versión actual."""
        d = self.cleaned_data
        values = dict(base)
        for key in ("present_threshold_pct", "absent_threshold_pct", "partial_credit", "min_ai_confidence"):
            values[key] = float(d[key])
        for key in ("series_window_min", "min_session_min", "min_attendees", "notice_margin_min", "min_sessions"):
            values[key] = int(d[key])
        for key in ("reference", "missing_sent_at", "justified_treatment", "third_party_justification", "score_method"):
            values[key] = d[key]
        values["purge_files_on_close"] = bool(d["purge_files_on_close"])
        values["excluded_user_ids"] = sorted(u.id for u in d["excluded_user_ids"])
        values["bands"] = d["bands"] or base.get("bands")
        values["reasons"] = {k: {"justifies": bool(d.get(f"reason_{k}")), "cap": None} for k, _ in REASONS}
        return values

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        ap.validate(self.to_values(ap.DEFAULTS))  # lanza ValidationError con mensajes en español
        return data
