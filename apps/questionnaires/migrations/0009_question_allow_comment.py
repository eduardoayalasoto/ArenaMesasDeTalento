from django.db import migrations, models


def enable_for_consultoria(apps, schema_editor):
    """Consultoría arranca con comentarios activados en todas las preguntas de todos sus cuestionarios
    (todas las versiones); el resto de las áreas queda apagado y se prende desde el editor."""
    Question = apps.get_model("questionnaires", "Question")
    Question.objects.filter(section__template__area__department__code="CONSUL").update(allow_comment=True)


class Migration(migrations.Migration):

    dependencies = [
        ("questionnaires", "0008_evaluacion_360"),
        ("catalog", "0020_evaluacion_360"),
    ]

    operations = [
        migrations.AddField(
            model_name="question",
            name="allow_comment",
            field=models.BooleanField(
                default=False, verbose_name="permite comentarios",
                help_text="Si se activa, quien evalúa puede dejar un comentario opcional en esta pregunta.",
            ),
        ),
        migrations.RunPython(enable_for_consultoria, migrations.RunPython.noop),
    ]
