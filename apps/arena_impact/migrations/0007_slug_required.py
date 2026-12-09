"""Spec 013: la clave (slug) de la reunión pasa a ser obligatoria, una vez asignada a las filas existentes."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("arena_impact", "0006_scheme_data")]
    operations = [
        migrations.AlterField(
            model_name="meetingseries", name="slug",
            field=models.SlugField(max_length=60, unique=True, verbose_name="clave"),
        ),
    ]
