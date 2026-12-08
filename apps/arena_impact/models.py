"""Impacto Arena (spec 012): asistencia a la Junta Semanal, justificaciones y score sugerido."""

from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

User = settings.AUTH_USER_MODEL


class MeetingSeries(models.Model):
    """Reunión recurrente (p. ej. «Junta Semanal Arena Analytics»)."""

    name = models.CharField("nombre", max_length=120, unique=True)
    attendance_chat = models.CharField("chat de la reunión", max_length=160, blank=True)
    justification_chat = models.CharField("chat de justificaciones", max_length=160, blank=True)
    weekdays = models.JSONField("días", default=list, help_text="0=lunes … 4=viernes")
    start_time = models.TimeField("hora de inicio")
    end_time = models.TimeField("hora de fin")
    is_active = models.BooleanField("activa", default=True)

    class Meta:
        verbose_name = "serie de reuniones"
        verbose_name_plural = "series de reuniones"

    def __str__(self):
        return self.name

    @property
    def scheduled_minutes(self) -> int:
        return (self.end_time.hour * 60 + self.end_time.minute) - (self.start_time.hour * 60 + self.start_time.minute)


class ImportBatch(models.Model):
    class Kind(models.TextChoices):
        ATTENDANCE = "ATTENDANCE", "Asistencia"
        JUSTIFICATIONS = "JUSTIFICATIONS", "Justificaciones"
        TIME_OFF = "TIME_OFF", "Vacaciones (Odoo)"

    class Status(models.TextChoices):
        VALIDATED = "VALIDATED", "Validado"
        PROCESSING = "PROCESSING", "Procesando"
        DONE = "DONE", "Procesado"
        DONE_WITH_PENDING = "DONE_WITH_PENDING", "Procesado con pendientes"
        FAILED = "FAILED", "Con error"

    series = models.ForeignKey(MeetingSeries, on_delete=models.PROTECT, related_name="batches")
    kind = models.CharField(max_length=14, choices=Kind.choices)
    sha256 = models.CharField(max_length=64)
    content = models.TextField(blank=True)
    header = models.JSONField(default=dict)
    status = models.CharField(max_length=18, choices=Status.choices, default=Status.VALIDATED)
    cursor = models.PositiveIntegerField(default=0)
    stats = models.JSONField(default=dict)
    uploaded_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()

    class Meta:
        indexes = [models.Index(fields=["series", "kind", "sha256"])]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.created_at:%d/%m/%Y}"


class MeetingSession(models.Model):
    class State(models.TextChoices):
        PENDING_REVIEW = "PENDING_REVIEW", "Por revisar"
        HELD = "HELD", "Realizada"
        CANCELLED = "CANCELLED", "Cancelada"
        OUT_OF_SERIES = "OUT_OF_SERIES", "Fuera de la serie"
        NO_DATA = "NO_DATA", "Sin datos"

    series = models.ForeignKey(MeetingSeries, on_delete=models.CASCADE, related_name="sessions")
    date = models.DateField("fecha")
    reported_start = models.TimeField("inicio reportado")
    reported_end = models.TimeField("fin reportado")
    duration_min = models.PositiveIntegerField("duración (min)", default=0)
    reference_min = models.PositiveIntegerField("referencia (min)", default=0)
    state = models.CharField(max_length=14, choices=State.choices, default=State.PENDING_REVIEW)
    period = models.ForeignKey(
        "catalog.EvaluationPeriod", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )
    notes = models.TextField(blank=True)
    source_batch = models.ForeignKey(ImportBatch, on_delete=models.SET_NULL, null=True, related_name="sessions")
    history = HistoricalRecords()

    class Meta:
        ordering = ["-date", "reported_start"]
        constraints = [
            models.UniqueConstraint(fields=["series", "date", "reported_start"], name="uniq_session_series_date_start")
        ]

    def __str__(self):
        return f"{self.series} · {self.date:%d/%m/%Y}"

    @property
    def counts(self) -> bool:
        return self.state == self.State.HELD


class AttendanceRecord(models.Model):
    class Match(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Confirmado"
        SUGGESTED = "SUGGESTED", "Sugerido"
        AMBIGUOUS = "AMBIGUOUS", "Ambiguo"
        UNASSIGNED = "UNASSIGNED", "Sin asignar"
        EXTERNAL = "EXTERNAL", "Externo"

    session = models.ForeignKey(MeetingSession, on_delete=models.CASCADE, related_name="records")
    raw_name = models.CharField(max_length=200)
    normalized_name = models.CharField(max_length=200)
    is_external = models.BooleanField(default=False)
    entered = models.TimeField(null=True, blank=True)
    left = models.TimeField(null=True, blank=True)
    minutes = models.PositiveIntegerField(default=0)
    connections = models.PositiveIntegerField(default=1)
    file_pct = models.PositiveIntegerField(null=True, blank=True)
    file_hint = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="attendance_records")
    match_status = models.CharField(max_length=10, choices=Match.choices, default=Match.UNASSIGNED)
    candidates = models.JSONField("candidatos", default=list, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "normalized_name"], name="uniq_record_session_name")
        ]

    def __str__(self):
        return self.raw_name


class PersonAlias(models.Model):
    alias_normalized = models.CharField(max_length=200, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="attendance_aliases")
    confirmed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class TeamAlias(models.Model):
    alias_normalized = models.CharField(max_length=200, unique=True)
    project = models.ForeignKey("catalog.Project", on_delete=models.CASCADE, related_name="attendance_aliases")
    confirmed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class Justification(models.Model):
    class AiStatus(models.TextChoices):
        PENDING = "PENDING", "Por interpretar"
        DONE = "DONE", "Interpretada"
        FAILED = "FAILED", "Falló la interpretación"
        MANUAL = "MANUAL", "Captura manual"

    batch = models.ForeignKey(ImportBatch, on_delete=models.CASCADE, related_name="justifications", null=True)
    row_hash = models.CharField(max_length=64, unique=True)
    session_date = models.DateField()
    sent_at = models.DateTimeField(null=True, blank=True)
    author_raw = models.CharField(max_length=200, blank=True)
    author_user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    covers_raw = models.TextField(blank=True)
    team_raw = models.CharField(max_length=300, blank=True)
    client_raw = models.CharField(max_length=300, blank=True)
    kind_raw = models.CharField(max_length=80, blank=True)
    reason_raw = models.CharField(max_length=300, blank=True)
    original_text = models.TextField(blank=True)
    ai_status = models.CharField(max_length=8, choices=AiStatus.choices, default=AiStatus.PENDING)
    ai_raw = models.JSONField(default=dict, blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ["-session_date", "id"]


class JustificationItem(models.Model):
    class Kind(models.TextChoices):
        NO_ATTEND = "NO_ATTEND", "No asiste"
        LATE = "LATE", "Llega tarde"
        LEAVE_EARLY = "LEAVE_EARLY", "Sale antes"
        POSTERIOR = "POSTERIOR", "Aviso posterior"

    class Reason(models.TextChoices):
        CLIENT = "CLIENT", "Cliente"
        TRAINING = "TRAINING", "Capacitación"
        PERSONAL = "PERSONAL", "Personal"
        HEALTH = "HEALTH", "Salud"
        TIME_OFF = "TIME_OFF", "Vacaciones / permiso"
        OTHER = "OTHER", "Otro"

    class Via(models.TextChoices):
        PERSON = "PERSON", "Nombrada"
        TEAM = "TEAM", "Por equipo"
        SELF = "SELF", "Ella/él mismo"

    class Status(models.TextChoices):
        ACCEPTED = "ACCEPTED", "Aceptado"
        TO_CONFIRM = "TO_CONFIRM", "Por confirmar"
        REJECTED = "REJECTED", "Rechazado"
        LATE_NOTICE = "LATE_NOTICE", "Extemporáneo"

    class Source(models.TextChoices):
        AI = "AI", "IA"
        RULE = "RULE", "Regla"
        MANUAL = "MANUAL", "Manual"

    justification = models.ForeignKey(Justification, on_delete=models.CASCADE, related_name="items")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="attendance_justifications")
    session = models.ForeignKey(MeetingSession, on_delete=models.CASCADE, null=True, blank=True, related_name="items")
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.NO_ATTEND)
    reason = models.CharField(max_length=10, choices=Reason.choices, default=Reason.OTHER)
    via = models.CharField(max_length=8, choices=Via.choices, default=Via.PERSON)
    project = models.ForeignKey("catalog.Project", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    confidence = models.DecimalField(max_digits=3, decimal_places=2, default=1)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.TO_CONFIRM)
    deadline_verified = models.BooleanField(default=True)
    source = models.CharField(max_length=7, choices=Source.choices, default=Source.AI)
    decided_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["justification", "user", "session"], name="uniq_item_just_user_session")
        ]


class ImpactParameterSet(models.Model):
    version = models.PositiveIntegerField(unique=True)
    values = models.JSONField()
    effective_from = models.DateField()
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    note = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ["-version"]

    def __str__(self):
        return f"Parámetros v{self.version}"


class SessionOutcome(models.Model):
    class State(models.TextChoices):
        PRESENT = "PRESENT", "Presente"
        PARTIAL = "PARTIAL", "Parcial"
        PARTIAL_JUSTIFIED = "PARTIAL_JUSTIFIED", "Parcial justificado"
        ABSENCE_JUSTIFIED = "ABSENCE_JUSTIFIED", "Ausencia justificada"
        ABSENT = "ABSENT", "Falta"
        NOT_APPLICABLE = "NOT_APPLICABLE", "No aplica"

    session = models.ForeignKey(MeetingSession, on_delete=models.CASCADE, related_name="outcomes")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="attendance_outcomes")
    state = models.CharField(max_length=18, choices=State.choices)
    presence_pct = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    credit = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    counts = models.BooleanField(default=True)
    item = models.ForeignKey(JustificationItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    flags = models.JSONField(default=dict, blank=True)
    explanation = models.JSONField(default=dict, blank=True)
    override_state = models.CharField(max_length=18, choices=State.choices, blank=True)
    override_reason = models.TextField(blank=True)
    override_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    params_version = models.ForeignKey(ImpactParameterSet, on_delete=models.PROTECT, null=True, related_name="+")
    history = HistoricalRecords()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["session", "user"], name="uniq_outcome_session_user")]
        indexes = [models.Index(fields=["session", "state"])]

    @property
    def effective_state(self) -> str:
        return self.override_state or self.state


class AttendanceScore(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="attendance_scores")
    period = models.ForeignKey("catalog.EvaluationPeriod", on_delete=models.CASCADE, related_name="attendance_scores")
    rate = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    suggested_score = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    sessions_counted = models.PositiveIntegerField(default=0)
    small_sample = models.BooleanField(default=False)
    params_version = models.ForeignKey(ImpactParameterSet, on_delete=models.PROTECT, null=True, related_name="+")
    computed_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "period"], name="uniq_attendance_score")]


class AIConfig(models.Model):
    """Configuración de la IA (fila única). La clave se guarda cifrada y nunca se muestra completa."""

    model = models.CharField("modelo", max_length=80, blank=True)
    api_key_enc = models.TextField(blank=True)
    key_last4 = models.CharField(max_length=4, blank=True)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "configuración de IA"
        verbose_name_plural = "configuración de IA"
