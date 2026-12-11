"""Spec 014: concesión de la clave de criterios de Arena Learn (solo Talento). Solo agrega lo que falta."""

from django.db import migrations

NEW_KEYS = ("arena_learn.manage",)


def add_grants(apps, schema_editor):
    from apps.access.seed import PROFILE_ORDER, SEED_MATRIX

    Profile = apps.get_model("access", "Profile")
    ProfileGrant = apps.get_model("access", "ProfileGrant")
    profiles = {p.slug: p for p in Profile.objects.filter(slug__in=PROFILE_ORDER)}
    for key in NEW_KEYS:
        for idx, slug in enumerate(PROFILE_ORDER):
            if slug in profiles:
                ProfileGrant.objects.get_or_create(
                    profile=profiles[slug], permission_key=key,
                    defaults={"scope": int(SEED_MATRIX[key][idx])},
                )


def remove_grants(apps, schema_editor):
    apps.get_model("access", "ProfileGrant").objects.filter(permission_key__in=NEW_KEYS).delete()


class Migration(migrations.Migration):
    dependencies = [("access", "0009_remove_arena_impact_edit")]

    operations = [migrations.RunPython(add_grants, remove_grants)]
