"""Spec 013: concesión de las claves nuevas de Impacto Arena por semestre. Solo agrega las que faltan."""

from django.db import migrations

NEW_KEYS = ("arena_meetings.manage", "arena_scheme.manage", "arena_scores.view", "arena_scores.adjust")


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
    dependencies = [("access", "0007_arena_attendance_grants")]

    operations = [migrations.RunPython(add_grants, remove_grants)]
