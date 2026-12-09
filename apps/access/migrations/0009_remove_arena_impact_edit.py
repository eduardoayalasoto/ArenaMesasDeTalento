from django.db import migrations

KEY = "arena_impact.edit"


def drop_grants(apps, schema_editor):
    """La captura manual del pilar se retiró (la reemplaza «Calificaciones»): se limpian sus concesiones huérfanas."""
    apps.get_model("access", "ProfileGrant").objects.filter(permission_key=KEY).delete()


class Migration(migrations.Migration):
    dependencies = [("access", "0008_arena_scheme_grants")]
    operations = [migrations.RunPython(drop_grants, migrations.RunPython.noop)]
