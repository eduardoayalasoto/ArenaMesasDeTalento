"""Spec 012: serie «Junta Semanal Arena Analytics» y parámetros v1 (valores iniciales del spec §8)."""

import datetime

from django.db import migrations

TECHNICAL_NAMES = ("Administrador Arena", "Usuario Prueba Consultor", "Usuario Prueba Gerente")

DEFAULTS = {
    "present_threshold_pct": 75,
    "absent_threshold_pct": 25,
    "partial_credit": 0.5,
    "reference": "max_presence",
    "series_window_min": 45,
    "min_session_min": 15,
    "min_attendees": 3,
    "notice_margin_min": 10,
    "missing_sent_at": "count_unverified",
    "justified_treatment": "neutral",
    "reasons": {k: {"justifies": True, "cap": None}
                for k in ("CLIENT", "TRAINING", "PERSONAL", "HEALTH", "TIME_OFF", "OTHER")},
    "third_party_justification": "leaders_only",
    "excluded_user_ids": [],
    "score_method": "linear",
    "bands": [[0.0, 1.0], [0.5, 2.0], [0.75, 3.0], [0.9, 4.0]],
    "min_sessions": 4,
    "min_ai_confidence": 0.80,
    "purge_files_on_close": True,
}


def seed(apps, schema_editor):
    Series = apps.get_model("arena_impact", "MeetingSeries")
    Params = apps.get_model("arena_impact", "ImpactParameterSet")
    User = apps.get_model("accounts", "User")
    Series.objects.get_or_create(
        name="Junta Semanal Arena Analytics",
        defaults={
            "attendance_chat": "Junta Semanal Arena Analytics",
            "justification_chat": "Justificaciones",
            "weekdays": [4],
            "start_time": datetime.time(10, 0),
            "end_time": datetime.time(11, 0),
        },
    )
    if not Params.objects.exists():
        values = dict(DEFAULTS)
        values["excluded_user_ids"] = list(
            User.objects.filter(full_name__in=TECHNICAL_NAMES).values_list("id", flat=True)
        )
        Params.objects.create(
            version=1, values=values, effective_from=datetime.date(2026, 1, 1),
            note="Valores iniciales (spec 012).",
        )


class Migration(migrations.Migration):
    dependencies = [
        ("arena_impact", "0001_initial"),
        ("accounts", "0001_initial"),
    ]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
