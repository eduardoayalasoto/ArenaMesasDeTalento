"""Modelo de usuario custom: el correo @arena-analytics.com es el identificador."""

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    """Manager que usa el email como identificador en lugar del username."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("El correo electrónico es obligatorio.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.TALENTO)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("El superusuario debe tener is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("El superusuario debe tener is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """Colaborador de Arena. «Lead / Gerente» y «Director» son marcas de la ficha (no dependen del nivel)."""

    class Role(models.TextChoices):
        COLABORADOR = "COLABORADOR", "Colaborador"
        TALENTO = "TALENTO", "Talento y Cultura"
        DIRECTOR = "DIRECTOR", "Director"

    # Se elimina el username heredado; el email es el identificador.
    username = None
    first_name = None
    last_name = None

    email = models.EmailField("correo electrónico", unique=True)
    full_name = models.CharField("nombre completo", max_length=160)
    area = models.ForeignKey(
        "catalog.Area",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="members",
        verbose_name="área",
    )
    level = models.ForeignKey(
        "catalog.SeniorityLevel",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="members",
        verbose_name="nivel de seniority",
    )
    role = models.CharField(
        "rol",
        max_length=12,
        choices=Role.choices,
        default=Role.COLABORADOR,
    )
    photo = models.ImageField(
        "fotografía", upload_to="fotos/", null=True, blank=True,
        help_text="Obligatoria; se muestra en tus resultados.",
    )
    # La foto se guarda en la BD (Vercel tiene FS de solo lectura): bytes + tipo MIME.
    photo_data = models.BinaryField(null=True, blank=True, editable=False)
    photo_mime = models.CharField(max_length=40, blank=True, default="")
    # Miniatura chica (64x64) para vistas con muchas fotos a la vez (p.ej. el
    # tablero de Escenario Actual) — evita transferir el JPEG de 400x400 por tarjeta.
    photo_thumb_data = models.BinaryField(null=True, blank=True, editable=False)
    # Lead directo (Arena Learn, spec 004): primer aprobador de solicitudes de curso.
    # Si está vacío, aprueba cualquier Lead del área del colaborador.
    direct_lead = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_reports",
        verbose_name="lead directo",
    )
    # Perfil de permisos (spec 005): uno por persona, independiente del nivel. Sin perfil →
    # se aplica "Colaborador" (falla cerrado). El superusuario lo ignora.
    profile = models.ForeignKey(
        "access.Profile",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="users",
        verbose_name="perfil",
    )
    must_change_password = models.BooleanField(
        "debe cambiar contraseña", default=False,
        help_text="Si está activo, se obliga a crear una nueva contraseña al ingresar.",
    )
    # Marcas de organigrama (reemplazan el nivel «Lead» como criterio): las fija Talento al editar.
    is_lead_flag = models.BooleanField(
        "Lead / Gerente", default=False,
        help_text="Lidera a un equipo: evalúa como líder y puede ser Lead directo.",
    )
    is_director_flag = models.BooleanField(
        "Director", default=False,
        help_text="Está en la cima del organigrama de su área.",
    )
    deleted_at = models.DateTimeField("eliminado el", null=True, blank=True)
    inactive_since = models.DateField(
        "fecha de baja", null=True, blank=True,
        help_text="Desde cuándo ya no está en la plantilla. Antes de esa fecha cuenta en la asistencia; después ya no se le espera.",
    )
    hire_date = models.DateField(
        "fecha de ingreso", null=True, blank=True,
        help_text="Cuándo entró a la empresa. Antes de esa fecha no se le esperan juntas ni cuentan sus faltas en Impacto Arena.",
    )
    date_joined = models.DateTimeField("fecha de alta", default=timezone.now)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    objects = UserManager()

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        ordering = ["full_name"]

    def __str__(self):
        return self.full_name or self.email

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.full_name.split(" ")[0] if self.full_name else self.email

    # --- Roles derivados (no se persisten) --------------------------------
    @property
    def is_lead(self) -> bool:
        """Lead / Gerente: lo marca Talento en la ficha de la persona (ya no deriva del nivel)."""
        return bool(self.is_lead_flag)

    @property
    def is_talento(self) -> bool:
        return self.role == self.Role.TALENTO

    @property
    def is_director(self) -> bool:
        return self.role == self.Role.DIRECTOR

    @property
    def is_admin(self) -> bool:
        """Capacidades de administración: Talento o superusuario."""
        return self.is_superuser or self.is_talento

    @property
    def leads_projects(self) -> bool:
        """Es responsable de al menos un proyecto activo (acceso a Entrega de Valor)."""
        from apps.catalog.vigencia import evaluable_q

        return self.responsible_projects.filter(evaluable_q()).exists()

    @property
    def validates_projects(self) -> bool:
        """Es Validador de Entrega de Valor de al menos un proyecto activo."""
        from apps.catalog.vigencia import evaluable_q

        return self.validated_projects.filter(evaluable_q()).exists()

    @property
    def has_photo(self) -> bool:
        return bool(self.photo_data)

    @property
    def initials(self) -> str:
        parts = (self.full_name or self.email).split()
        return (parts[0][:1] + (parts[1][:1] if len(parts) > 1 else "")).upper()


class UserAuditLog(models.Model):
    """Bitácora inmutable de la administración de usuarios (alta, edición, contraseña, baja, reinicios)."""

    class Kind(models.TextChoices):
        CREATED = "CREATED", "Alta"
        UPDATED = "UPDATED", "Edición"
        PASSWORD_RESET = "PASSWORD_RESET", "Contraseña restablecida"
        DEACTIVATED = "DEACTIVATED", "Baja (conserva historial)"
        DELETED = "DELETED", "Eliminación"
        EVALUATION_RESET = "EVALUATION_RESET", "Evaluación reiniciada"

    actor = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    target_user = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="audit_entries")
    # Foto fija de la persona (el usuario puede borrarse y la bitácora debe seguir siendo legible).
    target_label = models.CharField(max_length=220, blank=True)
    detail = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "movimiento de usuarios"
        verbose_name_plural = "bitácora de usuarios"
        ordering = ["-created_at", "-pk"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("La bitácora de usuarios es inmutable.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_kind_display()} · {self.target_label}"
