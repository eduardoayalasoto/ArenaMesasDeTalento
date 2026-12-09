"""Registra en Arena Learn los cursos del CSV «Mi Plan de Capacitación» (uno por fila y colaborador).

Uso:  python manage.py import_training_plan_csv <archivo.csv> [--apply]

Por omisión SIMULA. Idempotente: no duplica (colaborador + nombre del curso + plataforma). La persona se busca por
nombre completo sin acentos. «Curso completado» = True -> «Completado · por validar» (aún sin certificado);
False -> «En progreso». Los registros quedan marcados como importados (sin evidencia ni reseña).
"""

import csv
import unicodedata

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.learning.models import ApprovalStep, CatalogCourse, CourseRequest

PROVIDER_FIX = {"antrophic": "Anthropic"}


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn").strip()


class Command(BaseCommand):
    help = "Da de alta en Arena Learn los cursos de un CSV de planes de capacitación (simula salvo --apply)."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **opts):
        try:
            rows = list(csv.DictReader(open(opts["csv_path"], encoding="utf-8-sig")))
        except OSError as exc:
            raise CommandError(str(exc)) from exc
        rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in rows]
        User = get_user_model()
        by_name = {}
        for u in User.objects.filter(is_active=True):
            by_name.setdefault(_norm(u.full_name), []).append(u)
        created, skipped, missing = [], [], []
        with transaction.atomic():
            for r in rows:
                cands = by_name.get(_norm(r["Nombre"]), [])
                if len(cands) != 1:
                    missing.append(f"{r['Nombre']} ({'no encontrada' if not cands else 'ambigua'})")
                    continue
                user = cands[0]
                name = r["Nombre del curso"]
                provider = PROVIDER_FIX.get(_norm(r["Plataforma"]), r["Plataforma"])
                if CourseRequest.objects.filter(user=user, name__iexact=name, provider__iexact=provider).exists():
                    skipped.append(f"{user.full_name}: {name}")
                    continue
                done = r["Curso completado y carga de comprobante"].lower() == "true"
                note = r["Comentarios"]
                is_url = note.startswith("http")
                catalog = CatalogCourse.objects.filter(name__iexact=name, provider__iexact=provider).first()
                now = timezone.now()
                req = CourseRequest.objects.create(
                    user=user, catalog_course=catalog, name=name, provider=provider,
                    url=note if is_url else (catalog.url if catalog else ""),
                    justification="" if is_url else note,
                    origin=CourseRequest.Origin.REGISTRO_DIRECTO, is_imported=True,
                    status=CourseRequest.Status.COMPLETADA if done else CourseRequest.Status.AUTORIZADA,
                    payment_mode=CourseRequest.PaymentMode.NINGUNO,
                    submitted_at=now, authorized_at=now, closed_at=now if done else None,
                )
                ApprovalStep.objects.create(
                    request=req, stage=ApprovalStep.Stage.TALENTO, action=ApprovalStep.Action.REGISTRAR,
                    to_status=req.status, comment="Importado del CSV «Mi Plan de Capacitación».")
                created.append(f"{user.full_name}: {name} [{req.get_status_display()}]")
            if not opts["apply"]:
                transaction.set_rollback(True)
        self.stdout.write(("APLICADO" if opts["apply"] else "SIMULACIÓN (no se guardó nada)")
                          + f" · {len(created)} creados · {len(skipped)} ya existían · {len(missing)} sin persona")
        for label, items in (("Creados", created), ("Ya existían", skipped), ("Sin persona", missing)):
            for i in items:
                self.stdout.write(f"  {label}: {i}")
