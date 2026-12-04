"""Recalcula la asistencia de Impacto Arena (celdas y scores) con los parámetros vigentes.

Uso:  python manage.py arena_attendance_recompute [--period NOMBRE] [--include-closed] [--purge]
"""

from django.core.management.base import BaseCommand, CommandError

from apps.catalog.models import EvaluationPeriod
from apps.core.services import arena_attendance_engine as engine
from apps.core.services import arena_attendance_import as imp


class Command(BaseCommand):
    help = "Recalcula la asistencia de Impacto Arena; no toca periodos cerrados salvo --include-closed."

    def add_arguments(self, parser):
        parser.add_argument("--period", help="Nombre del periodo (por defecto, todos los no cerrados).")
        parser.add_argument("--include-closed", action="store_true")
        parser.add_argument("--purge", action="store_true", help="Vacía el texto crudo de los lotes del periodo.")

    def handle(self, *args, **opts):
        period = None
        if opts["period"]:
            period = EvaluationPeriod.objects.filter(name=opts["period"]).first()
            if not period:
                raise CommandError(f"No existe el periodo «{opts['period']}».")
        n = engine.recompute_all(skip_closed=not opts["include_closed"], only_period=period)
        self.stdout.write(f"Celdas recalculadas: {n}")
        if opts["purge"] and period:
            self.stdout.write(f"Lotes purgados: {imp.purge_batch_contents(period)}")
