from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("evaluations", "0017_evaluacion_360"),
    ]

    operations = [
        migrations.AddField(
            model_name="ownershipanswer",
            name="comment",
            field=models.TextField(blank=True, verbose_name="comentario"),
        ),
    ]
