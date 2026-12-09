"""Spec 013: siembra del catálogo de reuniones y de un esquema por periodo. Solo siembra y copia (sin servicios).

- La serie actual pasa a ser la reunión «junta-semanal» (conserva su id y toda su historia).
- Se crean «Be Arena Online» (evento, sin sesiones) y «Junta de Ciencia de Datos» (inactiva hasta fijar horario).
- Cada periodo recibe un esquema con la Junta Semanal al 100 % para todas las áreas; los periodos cerrados quedan
  congelados y su calificación publicada se copia como resultado HISTÓRICO (no se recalcula ni se republica).
El periodo abierto se calcula después del despliegue con `manage.py impact_scheme_backfill`.
"""

from django.db import migrations
from django.utils.text import slugify

EVENT_BANDS = [[0, 4], [None, 1]]


def seed(apps, schema_editor):
    Series = apps.get_model("arena_impact", "MeetingSeries")
    Scheme = apps.get_model("arena_impact", "ImpactScheme")
    Weight = apps.get_model("arena_impact", "SchemeWeight")
    Result = apps.get_model("arena_impact", "ImpactResult")
    Period = apps.get_model("catalog", "EvaluationPeriod")
    Department = apps.get_model("catalog", "Department")
    ArenaImpact = apps.get_model("evaluations", "ArenaImpactScore")

    used = set(Series.objects.exclude(slug__isnull=True).values_list("slug", flat=True))
    first = True
    for s in Series.objects.filter(slug__isnull=True).order_by("id"):
        base = "junta-semanal" if first else (slugify(s.name) or f"reunion-{s.pk}")
        first = False
        slug, n = base, 2
        while slug in used:
            slug, n = f"{base}-{n}", n + 1
        used.add(slug)
        s.slug, s.kind = slug, "SERIES"
        s.save(update_fields=["slug", "kind"])

    weekly = Series.objects.filter(slug="junta-semanal").first() or Series.objects.order_by("id").first()
    if not Series.objects.filter(slug="be-arena-online").exists():
        Series.objects.get_or_create(name="Be Arena Online", defaults=dict(
            slug="be-arena-online", kind="EVENT", attendance_chat="Be Arena Online",
            justification_chat="Justificaciones", event_dates=[], rules={"fault_bands": EVENT_BANDS},
            weekdays=[], is_active=True))
    if not Series.objects.filter(slug="junta-cd").exists():
        Series.objects.get_or_create(name="Junta de Ciencia de Datos", defaults=dict(
            slug="junta-cd", kind="SERIES", attendance_chat="Junta de Ciencia de Datos",
            justification_chat="Justificaciones", weekdays=[], is_active=False))
    if weekly is None:
        return

    departments = list(Department.objects.all())
    for period in Period.objects.all():
        closed = period.status == "CERRADO"
        scheme, created = Scheme.objects.get_or_create(
            period=period, defaults=dict(status="FROZEN" if closed else "ACTIVE",
                                         note="Esquema inicial: solo la Junta Semanal al 100 %."))
        if created:
            for d in departments:
                Weight.objects.get_or_create(scheme=scheme, department=d, meeting=weekly,
                                             defaults=dict(weight_pct=100))
        if closed:
            for a in ArenaImpact.objects.filter(period=period, score__isnull=False).select_related("user"):
                Result.objects.get_or_create(
                    period=period, user_id=a.user_id,
                    defaults=dict(department=None, calculated=a.score, final_score=a.score, published_score=a.score,
                                  status="LEGACY", breakdown={"legacy": True, "source": "ArenaImpactScore"}))


def unseed(apps, schema_editor):
    """Reversa acotada: quita solo lo que sembró esta migración (resultados históricos, esquemas y reuniones nuevas)."""
    Series = apps.get_model("arena_impact", "MeetingSeries")
    apps.get_model("arena_impact", "ImpactResult").objects.filter(status="LEGACY").delete()
    apps.get_model("arena_impact", "ImpactScheme").objects.all().delete()
    Series.objects.filter(slug__in=["be-arena-online", "junta-cd"], sessions__isnull=True, batches__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("arena_impact", "0005_scheme_schema"),
        ("catalog", "0020_evaluacion_360"),
        ("evaluations", "0018_ownershipanswer_comment"),
    ]
    operations = [migrations.RunPython(seed, unseed)]
