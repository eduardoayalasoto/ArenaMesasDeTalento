from django.db import migrations


def backfill_period(apps, schema_editor):
    """Cada justificación toma el periodo que cubre su fecha; cada lote, el de sus sesiones o justificaciones."""
    Period = apps.get_model("catalog", "EvaluationPeriod")
    Justification = apps.get_model("arena_impact", "Justification")
    Batch = apps.get_model("arena_impact", "ImportBatch")
    Session = apps.get_model("arena_impact", "MeetingSession")
    for p in Period.objects.all():
        Justification.objects.filter(period__isnull=True, session_date__gte=p.start_date, session_date__lte=p.end_date).update(period=p)
    for b in Batch.objects.filter(period__isnull=True):
        s = Session.objects.filter(source_batch=b, period__isnull=False).values_list("period_id", flat=True).first()
        j = Justification.objects.filter(batch=b, period__isnull=False).values_list("period_id", flat=True).first()
        pid = s or j
        if pid:
            Batch.objects.filter(pk=b.pk).update(period_id=pid)


class Migration(migrations.Migration):
    dependencies = [("arena_impact", "0008_sessions_cleanup_and_period")]
    operations = [migrations.RunPython(backfill_period, migrations.RunPython.noop)]
