"""Calcula el esquema de Impacto Arena del periodo abierto tras el despliegue (spec 013, US6).

Uso:  python manage.py impact_scheme_backfill [--period NOMBRE] [--apply]

Por omisión SIMULA: ejecuta el cálculo dentro de una transacción que se revierte y muestra los conteos.
Con --apply guarda los resultados calculados. NUNCA publica a ArenaImpactScore.
"""

from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.arena_impact.models import ImpactResult, ImpactScheme
from apps.catalog.models import EvaluationPeriod
from apps.core.services import arena_attendance_engine as engine
from apps.core.services import arena_impact_scheme as sch


class _Rollback(Exception):
    pass


class Command(BaseCommand):
    help = "Calcula (sin publicar) el esquema y las calificaciones del periodo abierto. Simula salvo --apply."

    def add_arguments(self, parser):
        parser.add_argument("--period", help="Nombre del periodo (por defecto, el periodo abierto).")
        parser.add_argument("--apply", action="store_true", help="Guarda los resultados (sin esto solo simula).")

    def _run(self, period):
        sch.ensure_scheme(period)
        engine.recompute_scores(period)
        results = ImpactResult.objects.filter(period=period)
        return {
            "esquema": ImpactScheme.objects.filter(period=period).values_list("status", flat=True).first(),
            "resultados": results.count(),
            "por_estado": dict(Counter(results.values_list("status", flat=True))),
        }

    def handle(self, *args, **opts):
        qs = EvaluationPeriod.objects.exclude(status="CERRADO")
        period = qs.filter(name=opts["period"]).first() if opts["period"] else qs.order_by("-start_date").first()
        if period is None:
            raise CommandError("No hay un periodo abierto con ese nombre.")
        apply = opts["apply"]
        try:
            with transaction.atomic():
                out = self._run(period)
                if not apply:
                    raise _Rollback
        except _Rollback:
            pass
        modo = "APLICADO" if apply else "SIMULACIÓN (no se guardó nada)"
        self.stdout.write(f"{modo} · periodo «{period.name}»")
        for k, v in out.items():
            self.stdout.write(f"  {k}: {v}")
        self.stdout.write("No se publicó nada a Impacto Arena.")
