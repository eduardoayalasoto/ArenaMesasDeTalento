"""Formularios de Impacto Arena (spec 012). Todo POST pasa por un Form."""

from django import forms
from django.contrib.auth import get_user_model
from django.urls import reverse

from django.db.models import Case, IntegerField, Value, When

from apps.arena_impact.models import (
    JustificationItem,
    LearnCondition,
    MeetingSeries,
    MeetingSession,
    SessionOutcome,
)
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
    reunion = forms.ModelChoiceField(MeetingSeries.objects.none(), label="Reunión", required=True,
                                     error_messages={"required": "Elige la reunión a la que pertenecen los archivos."})
    files = MultipleFileField(label="Archivos (.md de Claude y .xlsx de vacaciones)")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reunion"].queryset = MeetingSeries.objects.filter(is_active=True).order_by("name")
        self.fields["reunion"].empty_label = "Elige la reunión…"
        self.fields["reunion"].widget.attrs.update({
            "x-model": "r", "hx-get": reverse("arena_impact:meeting_prompts"), "hx-target": "#meeting-prompts",
            "hx-trigger": "change", "hx-sync": "this:replace", "hx-swap": "innerHTML",
        })
        self.fields["files"].widget.attrs.update({"accept": ".md,text/markdown,.xlsx", "multiple": True,
                                                  ":disabled": "!r"})
        _style(self)

    def clean_files(self):
        files = self.cleaned_data["files"]
        if not 1 <= len(files) <= 3:
            raise forms.ValidationError("Sube de uno a tres archivos (asistencia, justificaciones y vacaciones).")
        return files


class MatrixFilterForm(forms.Form):
    reunion = forms.ModelChoiceField(MeetingSeries.objects.none(), required=False, label="Reunión")
    period = forms.ModelChoiceField(EvaluationPeriod.objects.all(), required=False, label="Periodo")
    department = forms.ModelChoiceField(Department.objects.all(), required=False, label="Área")
    project = forms.ModelChoiceField(Project.objects.filter(is_active=True), required=False, label="Equipo (proyecto)")
    q = forms.CharField(required=False, label="Persona")
    state = forms.ChoiceField(choices=[("", "Todos los estados")] + STATE_CHOICES, required=False, label="Estado")
    reason = forms.ChoiceField(choices=[("", "Todos los motivos")] + JustificationItem.Reason.choices,
                               required=False, label="Motivo")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reunion"].queryset = MeetingSeries.objects.order_by(
            Case(When(slug="junta-semanal", then=Value(0)), default=Value(1), output_field=IntegerField()), "-is_active", "name")
        self.fields["reunion"].empty_label = None
        self.fields["department"].empty_label = "Todas las áreas"
        self.fields["project"].empty_label = "Todos los equipos"
        self.fields["period"].empty_label = None
        self.fields["period"].queryset = EvaluationPeriod.objects.order_by("-start_date")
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
    user = forms.ModelChoiceField(User.objects.filter(is_superuser=False).order_by("full_name"), required=False,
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
    user = forms.ModelChoiceField(User.objects.filter(is_superuser=False).order_by("full_name"), label="Persona")
    session = forms.ModelChoiceField(MeetingSession.objects.filter(state__in=["HELD", "PENDING_REVIEW"]), label="Sesión")
    kind = forms.ChoiceField(choices=JustificationItem.Kind.choices, label="Tipo")
    reason = forms.ChoiceField(choices=JustificationItem.Reason.choices, label="Motivo")
    note = forms.CharField(required=False, max_length=400, label="Nota")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


REASONS = JustificationItem.Reason.choices

DEFAULT_AI_MODEL = "claude-haiku-5-5"
AI_MODELS = [
    (DEFAULT_AI_MODEL, "Haiku 5.5 (recomendado)"),
    ("claude-sonnet-5-5", "Sonnet 5.5"),
    ("claude-opus-5-5", "Opus 5.5"),
]


WEEKDAYS = [("0", "Lun"), ("1", "Mar"), ("2", "Mié"), ("3", "Jue"), ("4", "Vie"), ("5", "Sáb"), ("6", "Dom")]


class AIConfigForm(forms.Form):
    """Modelo y clave de la IA. Se guarda solo (htmx) al cambiar cualquiera de los campos."""

    ai_model = forms.ChoiceField(required=False, choices=AI_MODELS, label="Modelo de IA", help_text=(
        "Modelo de Claude que lee los avisos de justificación. Haiku es el más rápido y barato y alcanza para esta tarea; "
        "Sonnet y Opus son más precisos pero más costosos. La IA solo interpreta texto: nunca decide asistencias ni calificaciones."))
    ai_api_key = forms.CharField(required=False, widget=forms.PasswordInput(render_value=False, attrs={
        "autocomplete": "off", "placeholder": "sk-ant-…"}), label="Clave de API de Anthropic", help_text=(
        "Credencial con la que la plataforma llama a Claude. Se guarda cifrada y nunca se vuelve a mostrar completa. "
        "Déjala vacía para conservar la actual."))
    ai_clear_key = forms.BooleanField(required=False, label="Quitar la clave guardada", help_text=(
        "Borra la clave guardada en la plataforma. Sin clave, los avisos de justificación quedan «por interpretar» hasta que captures otra."))

    def __init__(self, *args, current_model: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        if current_model and current_model not in dict(AI_MODELS):  # modelo del entorno: no se pierde
            self.fields["ai_model"].choices = [*AI_MODELS, (current_model, current_model)]
        self.fields.pop("ai_clear_key", None)
        _style(self)

    def clean_ai_model(self):
        return self.cleaned_data.get("ai_model") or DEFAULT_AI_MODEL

    def clean_ai_api_key(self):
        key = (self.cleaned_data.get("ai_api_key") or "").strip()
        if key and not key.startswith("sk-ant-"):
            raise forms.ValidationError("La clave de Anthropic empieza con «sk-ant-». Revisa que pegaste la completa.")
        return key


# Campos que ya no se capturan en «Configuración»: viven en el CRUD de Sesiones (una sola fuente de verdad).
SESSIONS_OWNED_FIELDS = ("present_threshold_pct", "absent_threshold_pct", "min_session_min", "min_attendees",
                         "series_start", "series_end", "series_tolerance_pct")


class ParametersForm(forms.Form):
    """Pantalla «Configuración». `help_text` de cada campo = texto del tooltip (ícono info) de la pantalla."""

    # --- Estados de asistencia ---
    present_threshold_pct = forms.DecimalField(label="Presente desde (%)", min_value=0, max_value=100, help_text=(
        "Porcentaje de la junta que alguien debe permanecer para contar como «Presente». Ejemplo: con 75 %, quien estuvo 45 de 60 minutos está presente."))
    absent_threshold_pct = forms.DecimalField(label="Falta por debajo de (%)", min_value=0, max_value=100, help_text=(
        "Quien permaneció menos de este porcentaje cuenta como «Falta». Entre este valor y el de «Presente» la persona queda en «Parcial». Debe ser menor que el de presente."))
    partial_credit = forms.DecimalField(label="Valor de un parcial (0 a 1)", min_value=0, max_value=1, help_text=(
        "Cuánto vale una asistencia parcial sin justificar al calcular la tasa. 1 = igual que presente, 0 = igual que falta, 0.5 = la mitad."))
    reference = forms.ChoiceField(label="Duración de referencia", choices=[
        ("max_presence", "Mayor permanencia"), ("session", "Duración de la sesión"), ("scheduled", "Duración programada")],
        help_text=(
        "Con qué duración se compara la permanencia de cada persona. «Mayor permanencia»: la de quien más tiempo estuvo, útil si la junta se cayó o la grabaron a medias. "
        "«Duración de la sesión»: la que dice el archivo. «Duración programada»: la de la serie, sin importar cuánto duró."))
    justified_treatment = forms.ChoiceField(label="Cómo cuentan las justificadas", choices=[
        ("neutral", "Salen del cálculo"), ("counts_as_attendance", "Cuentan como asistencia")], help_text=(
        "«Salen del cálculo»: una falta justificada no suma ni resta a la tasa (neutral). «Cuentan como asistencia»: se trata como si la persona hubiera estado."))

    # --- Reconocer sesiones ---
    series_weekdays = forms.MultipleChoiceField(
        label="Días de la junta", widget=forms.CheckboxSelectMultiple, choices=WEEKDAYS, help_text=(
            "Días de la semana en que se espera la reunión. Una sesión de cualquier otro día se ignora y no cuenta como junta."))
    series_start = forms.TimeField(label="Hora de inicio (CDMX)", widget=forms.TimeInput(attrs={"type": "time"}), help_text=(
        "Hora programada de inicio, en hora de Ciudad de México (GMT-6), para que todos se midan igual aunque estén en otra zona. "
        "Los reportes de Teams se convierten a esta zona al extraerlos."))
    series_end = forms.TimeField(label="Hora de fin (CDMX)", widget=forms.TimeInput(attrs={"type": "time"}), help_text=(
        "Hora programada de fin, en hora de Ciudad de México (GMT-6)."))
    series_tolerance_pct = forms.IntegerField(label="Tolerancia del horario (%)", min_value=0, max_value=100, help_text=(
        "Cuánto puede anticiparse el inicio o extenderse el fin, como porcentaje de la duración programada. "
        "Con 10 % y una junta de 60 minutos son 6 minutos. Lo que se salga más que eso no se reconoce como la junta."))
    min_session_min = forms.IntegerField(label="Duración mínima de sesión (min)", min_value=0, help_text=(
        "Las sesiones más cortas que esto se mandan a revisión en lugar de contarse como junta realizada."))
    min_attendees = forms.IntegerField(label="Asistentes mínimos", min_value=0, help_text=(
        "Las sesiones con menos asistentes que esto se mandan a revisión (puede ser una junta cancelada o una prueba)."))

    # --- Avisos ---
    notice_margin_min = forms.IntegerField(label="Margen para avisar (min)", min_value=0, help_text=(
        "Minutos después de la hora programada en que todavía se acepta un aviso como «a tiempo». Un aviso enviado después de ese margen cuenta como aviso posterior."))
    missing_sent_at = forms.ChoiceField(label="Aviso sin hora de envío", choices=[
        ("count_unverified", "Contar y marcar"), ("to_confirm", "Dejar por confirmar"), ("reject", "No contar")], help_text=(
        "Qué hacer cuando un aviso no trae la hora en que se envió y no se puede saber si fue a tiempo. «Contar y marcar» lo cuenta con la etiqueta «plazo sin verificar»; «Dejar por confirmar» lo manda a revisión."))
    third_party_justification = forms.ChoiceField(label="Avisos a nombre de otra persona", choices=[
        ("leaders_only", "Solo líderes y directores"), ("anyone", "Cualquiera"), ("always_confirm", "Siempre por confirmar")],
        help_text=(
        "Quién puede justificar a alguien más (por ejemplo «Ana y yo no podemos asistir»). «Solo líderes y directores» acepta avisos de líderes, owners y Directores sobre su gente; los demás avisos de terceros quedan por confirmar."))
    min_ai_confidence = forms.DecimalField(label="Confianza mínima de la IA (0 a 1)", min_value=0, max_value=1, help_text=(
        "La IA indica qué tan segura está de a quién se refiere cada aviso. Por debajo de este valor el aviso queda por confirmar en vez de aplicarse solo. 0.80 es un buen punto de partida."))

    # --- Calificación sugerida ---
    score_method = forms.ChoiceField(label="Método de calificación", widget=forms.RadioSelect, choices=[
        ("linear", "Lineal"), ("bands", "Por bandas")], help_text=(
        "Cómo se convierte la tasa de asistencia en una calificación sugerida de 1 a 4. «Lineal» la calcula con una fórmula continua; «Por bandas» usa los cortes que tú definas."))
    band_2_pct = forms.IntegerField(required=False, min_value=1, max_value=100, label="Calificación 2 desde (%)", help_text=(
        "Tasa mínima de asistencia para obtener 2. Por debajo de este valor la calificación es 1."))
    band_3_pct = forms.IntegerField(required=False, min_value=1, max_value=100, label="Calificación 3 desde (%)", help_text=(
        "Tasa mínima de asistencia para obtener 3. Debe ser mayor que la de 2."))
    band_4_pct = forms.IntegerField(required=False, min_value=1, max_value=100, label="Calificación 4 desde (%)", help_text=(
        "Tasa mínima de asistencia para obtener 4. Debe ser mayor que la de 3."))
    excluded_user_ids = forms.ModelMultipleChoiceField(
        User.objects.filter(is_active=True).order_by("full_name"), required=False, widget=forms.CheckboxSelectMultiple,
        label="Cuentas excluidas", help_text=(
        "Cuentas técnicas o de prueba (por ejemplo la que graba la junta) que no son colaboradores. Se ignoran en la matriz y en los cálculos."))

    # --- Datos y bitácora ---
    purge_files_on_close = forms.BooleanField(required=False, label="Borrar el texto original al cerrar el periodo", help_text=(
        "Al cerrar un periodo se elimina el texto crudo de los archivos cargados (nombres y mensajes). Los resultados y la bitácora se conservan."))
    note = forms.CharField(required=False, max_length=300, label="Motivo del cambio", help_text=(
        "Una frase que queda en el historial de versiones para explicar por qué cambiaron las reglas. Recomendado cuando modificas los parámetros de asistencia."))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key, label in REASONS:
            self.fields[f"reason_{key}"] = forms.BooleanField(required=False, label=label)
        _style(self)
        # Los checkbox de lista (cuentas excluidas) y los radio se pintan a mano en la plantilla.
        self.fields["score_method"].widget.attrs.pop("class", None)
        self.fields["excluded_user_ids"].widget.attrs.pop("class", None)
        self.fields["series_weekdays"].widget.attrs.pop("class", None)

    @classmethod
    def initial_from(cls, params, series=None) -> dict:
        data = dict(params)
        if series is not None:
            data.update(series_weekdays=[str(d) for d in series.weekdays], series_start=series.start_time,
                        series_end=series.end_time)
        scores = {int(b[1]): round(float(b[0]) * 100) for b in params["bands"]}
        data["band_2_pct"], data["band_3_pct"], data["band_4_pct"] = scores.get(2, 50), scores.get(3, 75), scores.get(4, 90)
        for key, _label in REASONS:
            data[f"reason_{key}"] = params["reasons"].get(key, {}).get("justifies", True)
        return data

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        if data["series_end"] <= data["series_start"]:
            self.add_error("series_end", "La hora de fin debe ser posterior a la de inicio.")
            return data
        if data["score_method"] == "bands":
            for key in ("band_2_pct", "band_3_pct", "band_4_pct"):
                if data.get(key) is None:
                    self.add_error(key, "Indica el porcentaje de esta banda.")
            if self.errors:
                return data
        ap.validate(self.to_values(ap.DEFAULTS))  # lanza ValidationError con mensajes en español
        return data

    def to_values(self, base: dict) -> dict:
        """Valores de parámetros (sin la parte de IA) mezclados sobre la versión actual."""
        d = self.cleaned_data
        values = dict(base)
        for key in ("present_threshold_pct", "absent_threshold_pct", "partial_credit", "min_ai_confidence"):
            values[key] = float(d[key])
        for key in ("series_tolerance_pct", "min_session_min", "min_attendees", "notice_margin_min"):
            values[key] = int(d[key])
        for key in ("reference", "missing_sent_at", "justified_treatment", "third_party_justification", "score_method"):
            values[key] = d[key]
        values["purge_files_on_close"] = bool(d["purge_files_on_close"])
        values["excluded_user_ids"] = sorted(u.id for u in d["excluded_user_ids"])
        cuts = [d.get("band_2_pct"), d.get("band_3_pct"), d.get("band_4_pct")]
        if all(c is not None for c in cuts):
            values["bands"] = [[0.0, 1.0], *[[c / 100, float(score)] for c, score in zip(cuts, (2, 3, 4), strict=True)]]
        values["reasons"] = {k: {"justifies": bool(d.get(f"reason_{k}")), "cap": None} for k, _ in REASONS}
        return values


# --- Catálogo de reuniones y eventos (spec 013) ---------------------------------------------------

WEEKDAY_CHOICES = [(0, "Lunes"), (1, "Martes"), (2, "Miércoles"), (3, "Jueves"), (4, "Viernes"), (5, "Sábado"), (6, "Domingo")]


def parse_event_dates(text: str) -> list[str]:
    """Fechas de un evento: una por línea o separadas por coma, en DD/MM/AAAA o AAAA-MM-DD. Devuelve ISO ordenadas."""
    from datetime import date

    out = set()
    for raw in (text or "").replace(";", ",").replace("\n", ",").split(","):
        raw = raw.strip()
        if not raw:
            continue
        try:
            if "/" in raw:
                d, m, y = (int(x) for x in raw.split("/"))
                out.add(date(y, m, d).isoformat())
            else:
                out.add(date.fromisoformat(raw).isoformat())
        except (ValueError, TypeError) as exc:
            raise forms.ValidationError(f"«{raw}» no es una fecha válida (usa DD/MM/AAAA).") from exc
    return sorted(out)


def parse_fault_bands(text: str):
    """«0=4, 1=3, 2=2, +=1» -> [[0, 4], [1, 3], [2, 2], [None, 1]] (`+` = sin tope). Vacío = heredar."""
    text = (text or "").strip()
    if not text:
        return None
    bands = []
    for part in text.replace(";", ",").split(","):
        if "=" not in part:
            raise forms.ValidationError("Cada banda se escribe «faltas=calificación», por ejemplo 0=4, 1=3, +=1.")
        cap, score = (x.strip() for x in part.split("=", 1))
        try:
            bands.append([None if cap in ("+", "más", "mas") else float(cap) if "." in cap else int(cap), float(score)])
        except ValueError as exc:
            raise forms.ValidationError("Las faltas y la calificación de cada banda deben ser números.") from exc
    errors = ap.fault_band_errors(bands)
    if errors:
        raise forms.ValidationError(errors[0])
    return bands


def format_fault_bands(bands) -> str:
    return ", ".join(("+" if cap is None else f"{cap:g}") + f"={score:g}" for cap, score in bands)


class MeetingForm(forms.ModelForm):
    """Alta y edición de una reunión (recurrente o evento). Lo que se deja vacío hereda las reglas globales."""

    weekdays = forms.MultipleChoiceField(choices=WEEKDAY_CHOICES, required=False, label="Días de la reunión",
                                         widget=forms.CheckboxSelectMultiple)
    event_dates_text = forms.CharField(required=False, label="Fechas del evento", widget=forms.Textarea(attrs={"rows": 2}),
                                       help_text="Una o varias fechas (DD/MM/AAAA), separadas por coma.")
    present_threshold_pct = forms.IntegerField(required=False, min_value=0, max_value=100,
                                               label="Permanencia para contar asistencia (%)",
                                               help_text="Vacío = la regla global de Configuración.")
    absent_threshold_pct = forms.IntegerField(required=False, min_value=0, max_value=100,
                                              label="Por debajo de esto es falta (%)")
    min_session_min = forms.IntegerField(required=False, min_value=0, label="Duración mínima de la sesión (min)")
    min_attendees = forms.IntegerField(required=False, min_value=0, label="Asistentes mínimos para que cuente")
    faults_4 = forms.DecimalField(required=False, min_value=0, decimal_places=1, label="Calificación 4: hasta (faltas injustificadas)",
                                  help_text="Máximo de faltas injustificadas para obtener 4. Admite medias faltas (0.5).")
    faults_3 = forms.DecimalField(required=False, min_value=0, decimal_places=1, label="Calificación 3: hasta (faltas injustificadas)",
                                  help_text="Máximo de faltas injustificadas para obtener 3. Debe ser mayor que el de la calificación 4.")
    faults_2 = forms.DecimalField(required=False, min_value=0, decimal_places=1, label="Calificación 2: hasta (faltas injustificadas)",
                                  help_text="Máximo de faltas injustificadas para obtener 2. Más que esto es calificación 1.")
    confirm_reclassify = forms.BooleanField(required=False, label="Entiendo que se reclasificarán las sesiones ya cargadas")

    class Meta:
        model = MeetingSeries
        fields = ["name", "kind", "start_time", "end_time"]
        labels = {"name": "Nombre", "kind": "Tipo", "start_time": "Hora de inicio",
                  "end_time": "Hora de fin"}
        widgets = {"start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inst = self.instance
        # Antes de _style(): leer los errores de un form enlazado ejecuta clean(), que ya necesita el horario anterior.
        self._old_schedule = self._schedule_of(inst) if inst.pk else None
        if inst.pk:
            self.initial["weekdays"] = [str(d) for d in inst.weekdays or []]
            self.initial["event_dates_text"] = ", ".join(inst.event_dates or [])
            rules = inst.rules or {}
            for key in ("present_threshold_pct", "absent_threshold_pct", "min_session_min", "min_attendees"):
                if key in rules:
                    self.initial[key] = rules[key]
        bands = (inst.rules or {}).get("fault_bands") or ap.current()[0]["fault_bands"]
        by_score = {int(b[1]): b[0] for b in bands if b[0] is not None}
        for score in (4, 3, 2):
            if score in by_score:
                self.initial[f"faults_{score}"] = by_score[score]
        _style(self)
        self.fields["weekdays"].widget.attrs.pop("class", None)
        self.fields["kind"].widget.attrs["x-model"] = "kind"
        self.fields["confirm_reclassify"].widget.attrs["class"] = "checkbox"

    @staticmethod
    def _schedule_of(m):
        return (m.kind, tuple(m.weekdays or []), m.start_time, m.end_time, tuple(m.event_dates or []))

    def clean_name(self):
        name = (self.cleaned_data["name"] or "").strip()
        clash = MeetingSeries.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError("Ya existe una reunión con ese nombre.")
        return name

    def clean_event_dates_text(self):
        return parse_event_dates(self.cleaned_data.get("event_dates_text", ""))

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        kind = data["kind"]
        if kind == MeetingSeries.Kind.SERIES:
            days = sorted(int(d) for d in data.get("weekdays") or [])
            if not days:
                self.add_error("weekdays", "Elige al menos un día de la semana.")
            if not data.get("start_time") or not data.get("end_time"):
                self.add_error("start_time", "Indica la hora de inicio y la de fin.")
            elif data["end_time"] <= data["start_time"]:
                self.add_error("end_time", "La hora de fin debe ser posterior a la de inicio.")
            data["weekdays"], data["event_dates_text"] = days, []
        else:
            if not data.get("event_dates_text"):
                self.add_error("event_dates_text", "Indica al menos una fecha del evento.")
            data["weekdays"] = []
        rules = {k: data[k] for k in ("present_threshold_pct", "absent_threshold_pct", "min_session_min", "min_attendees")
                 if data.get(k) is not None}
        caps = [data.get("faults_4"), data.get("faults_3"), data.get("faults_2")]
        if kind == MeetingSeries.Kind.SERIES and any(c is not None for c in caps):
            if any(c is None for c in caps):
                self.add_error("faults_2", "Completa las tres calificaciones (4, 3 y 2) o déjalas todas vacías.")
            else:
                bands = [[float(caps[0]), 4], [float(caps[1]), 3], [float(caps[2]), 2], [None, 1]]
                if bands[:3] != sorted(bands[:3]) or len({b[0] for b in bands[:3]}) < 3:
                    self.add_error("faults_3", "Cada calificación menor admite más faltas que la anterior: 4 < 3 < 2.")
                elif [[b[0], b[1]] for b in bands] != [[c, sc] for c, sc in ap.current()[0]["fault_bands"]]:
                    rules["fault_bands"] = [[int(c) if c == int(c) else c, sc] if c is not None else [None, sc] for c, sc in bands]
        merged = dict(ap.current()[0])
        merged.update(rules)
        try:
            ap.validate(merged)
        except forms.ValidationError as exc:
            for msg in exc.messages:
                self.add_error(None, msg)
        data["_rules"] = rules
        if self.instance.pk and not self.errors:
            new = (kind, tuple(data.get("weekdays") or []), data.get("start_time"), data.get("end_time"),
                   tuple(data.get("event_dates_text") or []))
            if new != self._old_schedule and self.instance.sessions.exists() and not data.get("confirm_reclassify"):
                n = self.instance.sessions.count()
                self.add_error("confirm_reclassify",
                               f"Cambiar el horario o las fechas reclasifica {n} sesión(es) ya cargada(s) y recalcula "
                               "las calificaciones. Marca esta casilla para confirmar.")
        return data

    def save(self, commit=True):
        from apps.core.services import arena_impact_meetings as svc

        obj = super().save(commit=False)
        d = self.cleaned_data
        obj.weekdays = d["weekdays"] if obj.kind == MeetingSeries.Kind.SERIES else []
        obj.event_dates = d["event_dates_text"] if obj.kind == MeetingSeries.Kind.EVENT else []
        obj.rules = d["_rules"]
        if obj.kind == MeetingSeries.Kind.EVENT:
            obj.start_time = obj.end_time = None
        if not obj.slug:
            obj.slug = svc.unique_slug(obj.name)
        if commit:
            obj.save()
        return obj

    @property
    def schedule_changed(self) -> bool:
        return self.instance.pk is not None and self._old_schedule is not None and \
            self._schedule_of(self.instance) != self._old_schedule


# --- Esquema (matriz de ponderación) y calificaciones (spec 013) -----------------------------------

class SchemeForm(forms.Form):
    """Una celda por (área, reunión): `w_<área>_<reunión>`. La suma de cada fila (100 %) se valida en el servicio."""

    note = forms.CharField(required=False, max_length=300, label="Nota del esquema")
    confirm = forms.BooleanField(required=False)

    def __init__(self, *args, departments, meetings, **kwargs):
        super().__init__(*args, **kwargs)
        self.departments, self.meetings = departments, meetings
        errs = {"invalid": "Escribe un número.", "min_value": "No puede ser negativa.",
                "max_value": "No puede pasar de 100.", "max_decimal_places": "Máximo dos decimales."}
        for d in departments:
            for m in meetings:
                self.fields[f"w_{d.id}_{m.id}"] = forms.DecimalField(
                    required=False, min_value=0, max_value=100, decimal_places=2, max_digits=5,
                    label=f"Ponderación de {m.name} en {d.name}", error_messages=errs)
            self.fields[f"w_{d.id}_learn"] = forms.DecimalField(
                required=False, min_value=0, max_value=100, decimal_places=2, max_digits=5,
                label=f"Ponderación de Arena Learn en {d.name}", error_messages=errs)

    def values(self) -> dict:
        from decimal import Decimal

        out = {}
        for d in self.departments:
            for m in self.meetings:
                v = self.cleaned_data.get(f"w_{d.id}_{m.id}")
                out[(d.id, m.id)] = (v if v is not None else Decimal("0")).quantize(Decimal("0.01"))
            lv = self.cleaned_data.get(f"w_{d.id}_learn")
            out[(d.id, "learn")] = (lv if lv is not None else Decimal("0")).quantize(Decimal("0.01"))
        return out


class AdjustForm(forms.Form):
    mode = forms.ChoiceField(choices=[("DELTA", "Sumar o restar"), ("FIXED", "Valor fijo")], label="Tipo de ajuste")
    value = forms.DecimalField(max_digits=4, decimal_places=2, label="Valor",
                               help_text="Sumar o restar: por ejemplo -0.5 o 0.25. Valor fijo: de 1 a 4.")
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), label="Motivo del ajuste")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["value"].widget.attrs.update({"step": "0.01", "inputmode": "decimal"})
        _style(self)

    def clean_reason(self):
        reason = (self.cleaned_data["reason"] or "").strip()
        if not reason:
            raise forms.ValidationError("El motivo es obligatorio.")
        return reason


class PublishForm(forms.Form):
    include_review = forms.BooleanField(required=False, label="Incluir también a quienes están en «Revisar»")
    reason = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}),
                             label="Motivo (obligatorio si el periodo está cerrado)")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class ScoresFilterForm(forms.Form):
    period = forms.ModelChoiceField(EvaluationPeriod.objects.all(), required=False, label="Periodo")
    department = forms.ModelChoiceField(Department.objects.all(), required=False, label="Área")
    state = forms.ChoiceField(required=False, label="Estado", choices=[
        ("", "Todos los estados"), ("OK", "Listo"), ("REVIEW", "Revisar"), ("NO_DATA", "Sin datos"),
        ("LEGACY", "Histórico"), ("pending", "Sin publicar o desactualizada")])
    q = forms.CharField(required=False, label="Persona")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["period"].empty_label = None
        self.fields["period"].queryset = EvaluationPeriod.objects.order_by("-start_date")
        self.fields["department"].empty_label = "Todas las áreas"
        self.fields["q"].widget.attrs["placeholder"] = "Buscar persona…"
        _style(self)


# --- Criterios de Arena Learn (spec 014) --------------------------------------------------------

GRADE_CHOICES = [(i, str(i)) for i in range(0, 5)]


class LearnCriteriaNewForm(forms.Form):
    period = forms.ModelChoiceField(queryset=EvaluationPeriod.objects.none(), label="Periodo",
                                    help_text="Solo aparecen los periodos que todavía no tienen criterios (uno por semestre).")

    def __init__(self, *args, available, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["period"].queryset = available
        self.fields["period"].error_messages["required"] = "Elige un periodo."
        _style(self)


class LearnCriteriaForm(forms.Form):
    base_grade = forms.TypedChoiceField(choices=GRADE_CHOICES, coerce=int, label="Calificación si no cumple ninguna regla",
                                        help_text="Lo que obtiene quien no cumple ninguna regla de abajo (normalmente 0).")
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Nota del criterio",
                           help_text="Por qué se califica así este semestre.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class LearnRuleForm(forms.Form):
    grade = forms.TypedChoiceField(choices=GRADE_CHOICES, coerce=int, label="Calificación que otorga",
                                   help_text="Quien cumpla todas las condiciones de la regla obtiene esta calificación.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class LearnConditionForm(forms.ModelForm):
    """Una condición medible de una regla: qué se mide, el mínimo y, si hace falta, de qué tipo, etiqueta o curso."""

    kind = forms.ChoiceField(required=False, label="Solo de este tipo", help_text="Vacío: cualquier tipo de aprendizaje.")

    class Meta:
        model = LearnCondition
        fields = ["metric", "minimum", "kind", "tag", "course"]
        labels = {"metric": "Qué se mide", "minimum": "Mínimo requerido", "tag": "Solo con esta etiqueta",
                  "course": "Solo de este curso"}
        help_texts = {"minimum": "Se cumple con este valor o más.", "tag": "Vacío: cualquier etiqueta.",
                      "course": "Vacío: cualquier curso. Sirve para pedir una certificación concreta."}

    def __init__(self, *args, **kwargs):
        from apps.learning.models import CatalogCourse, CourseKind, Tag

        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = [("", "Cualquier tipo"), *CourseKind.choices]
        self.fields["tag"].queryset = Tag.objects.filter(is_active=True)
        self.fields["tag"].empty_label = "Cualquier etiqueta"
        self.fields["course"].queryset = CatalogCourse.objects.filter(is_active=True)
        self.fields["course"].empty_label = "Cualquier curso"
        self.fields["minimum"].widget.attrs.update({"min": "0.5", "step": "0.5", "inputmode": "decimal"})
        _style(self)

    def clean_minimum(self):
        v = self.cleaned_data["minimum"]
        if v is None or v <= 0:
            raise forms.ValidationError("Debe ser mayor a 0.")
        return v
