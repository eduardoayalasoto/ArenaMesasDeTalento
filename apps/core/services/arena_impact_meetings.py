"""Catálogo de reuniones y eventos de Impacto Arena (spec 013): alta, activación y prompts por reunión.

La edición de datos va en `MeetingForm` (validación) y aquí queda lo que no es del formulario: unicidad de la clave,
bloqueo al desactivar una reunión con ponderación, conteos de sesiones y los prompts personalizados por reunión.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.text import slugify

from apps.arena_impact import prompt_texts


class MeetingError(ValidationError):
    """Error de negocio con mensaje listo para mostrar."""


def unique_slug(name: str, *, exclude_pk=None) -> str:
    from apps.arena_impact.models import MeetingSeries

    base = slugify(name)[:50] or "reunion"
    slug, n = base, 2
    while MeetingSeries.objects.filter(slug=slug).exclude(pk=exclude_pk).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def session_counts(meeting) -> dict:
    """Cuántas sesiones y calificaciones dependen de la configuración de la reunión."""
    from apps.arena_impact.models import MeetingScore

    return {"sessions": meeting.sessions.count(),
            "held": meeting.sessions.filter(state="HELD").count(),
            "scores": MeetingScore.objects.filter(meeting=meeting).count()}


def weighted_areas(meeting) -> list[str]:
    """Áreas que ponderan esta reunión (> 0 %) en un esquema que aún se puede editar."""
    from apps.arena_impact.models import SchemeWeight

    qs = (SchemeWeight.objects.filter(meeting=meeting, weight_pct__gt=0).exclude(scheme__status="FROZEN")
          .select_related("department").order_by("department__name"))
    return sorted({w.department.name for w in qs})


@transaction.atomic
def toggle(meeting):
    """Activa o desactiva. No se desactiva una reunión que todavía pondera en algún esquema editable."""
    if meeting.is_active:
        areas = weighted_areas(meeting)
        if areas:
            raise MeetingError(
                f"No puedes desactivar «{meeting.name}»: todavía tiene ponderación en {', '.join(areas)}. "
                "Ponla en 0 % en el esquema y vuelve a intentarlo.")
    meeting.is_active = not meeting.is_active
    meeting.save(update_fields=["is_active"])
    return meeting


# --- Prompts por reunión ----------------------------------------------------------------------

_CLOSE = "```\n"


def _insert_before_last_fence(text: str, block: str) -> str:
    head, _sep, tail = text.rpartition(_CLOSE)
    return head + block + _CLOSE + tail


def render_prompt(kind: str, meeting) -> str:
    """Prompt de asistencia («ATTENDANCE») o de justificaciones («JUSTIFICATIONS») con el nombre, la clave y el chat de
    la reunión. Parte del prompt vigente: solo cambia el encabezado del archivo y la indicación del chat."""
    attendance = kind == "ATTENDANCE"
    text = prompt_texts.ATTENDANCE_PROMPT if attendance else prompt_texts.JUSTIFICATIONS_PROMPT
    chat = (meeting.attendance_chat if attendance else meeting.justification_chat) or meeting.name
    title = "# Asistencia · <Nombre del chat>" if attendance else "# Justificaciones · <Nombre del chat>"
    header = f"  {title}\n"
    if header not in text:
        raise MeetingError("El prompt base cambió y ya no se puede personalizar por reunión.")
    text = text.replace(header, header + f"  - **Reunión:** {meeting.name}\n  - **Clave:** {meeting.slug}\n", 1)
    if attendance:
        old = "ligada al CHAT ACTIVO en Teams (el que tengo abierto en pantalla)"
        new = (f"«{meeting.name}» (clave {meeting.slug}), ligada al CHAT ACTIVO en Teams "
               f"(el que tengo abierto en pantalla y que debe llamarse «{chat}»)")
    else:
        old = "a la que corresponde el CHAT ACTIVO en Teams (el que tengo abierto en pantalla)"
        new = (f"(reunión «{meeting.name}», clave {meeting.slug}) a la que corresponde el CHAT ACTIVO en Teams "
               f"(el que tengo abierto en pantalla y que debe llamarse «{chat}»)")
    if old not in text:
        raise MeetingError("El prompt base cambió y ya no se puede personalizar por reunión.")
    text = text.replace(old, new, 1)
    block = (f"\nRESPONSABILIDAD\nEjecuta este prompt solo en el chat «{chat}»: quien lo ejecuta es responsable de que sea "
             "el chat correcto. Si el chat activo no es ese, dímelo y detente.\n")
    return _insert_before_last_fence(text, block)
