"""Coincidencia de nombres del reporte con colaboradores (spec 012 §7.6). Nunca adivina."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


def normalize(name: str) -> str:
    """Minúsculas, sin acentos, sin «(externo)», sin dobles espacios; acepta «Apellido, Nombre»."""
    s = re.sub(r"\((externo|invitado)\)", " ", name or "", flags=re.I)
    if "," in s:
        last, first = s.split(",", 1)
        s = f"{first} {last}"
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9ñ ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class MatchResult:
    status: str                      # CONFIRMED / SUGGESTED / AMBIGUOUS / UNASSIGNED / EXTERNAL
    user_id: int | None = None
    candidates: list[int] = field(default_factory=list)


def build_index(users) -> dict[int, set[str]]:
    """{user_id: {palabras}} de los usuarios dados (iterable de objetos con id y full_name)."""
    return {u.id: set(normalize(u.full_name).split()) for u in users}


def match_person(raw_name: str, index: dict[int, set[str]], names: dict[int, str], aliases: dict[str, int],
                 *, is_external: bool = False) -> MatchResult:
    if is_external:
        return MatchResult("EXTERNAL")
    norm = normalize(raw_name)
    if not norm:
        return MatchResult("UNASSIGNED")
    if norm in aliases and aliases[norm] in index:
        return MatchResult("CONFIRMED", aliases[norm])
    exact = [uid for uid, n in names.items() if n == norm]
    if len(exact) == 1:
        return MatchResult("CONFIRMED", exact[0])
    words = set(norm.split())
    if len(words) == 1:
        cands = [uid for uid, w in index.items() if words <= w]
        if len(cands) == 1:
            return MatchResult("SUGGESTED", cands[0], cands)
        return MatchResult("AMBIGUOUS" if cands else "UNASSIGNED", None, cands)
    # subconjunto de palabras: todas las del reporte están en el nombre completo del usuario
    cands = [uid for uid, w in index.items() if words <= w]
    if len(cands) == 1:
        return MatchResult("CONFIRMED", cands[0], cands)
    if len(cands) > 1:
        return MatchResult("AMBIGUOUS", None, cands)
    # y al revés: el nombre del reporte trae más palabras que el registro (p. ej. segundo apellido)
    cands = [uid for uid, w in index.items() if len(w) >= 2 and w <= words]
    if len(cands) == 1:
        return MatchResult("CONFIRMED", cands[0], cands)
    return MatchResult("AMBIGUOUS" if cands else "UNASSIGNED", None, cands)


def load_context():
    """(index, names, aliases) con los usuarios activos y los alias confirmados."""
    from django.contrib.auth import get_user_model

    from apps.arena_impact.models import PersonAlias

    # también quien ya está de baja: su asistencia pasada se asigna sola y no se pregunta
    users = list(get_user_model().objects.filter(is_superuser=False))
    active_names = {normalize(u.full_name) for u in users if u.is_active}
    users = [u for u in users if u.is_active or normalize(u.full_name) not in active_names]  # empate: gana la activa
    index = build_index(users)
    names = {u.id: normalize(u.full_name) for u in users}
    aliases = dict(PersonAlias.objects.values_list("alias_normalized", "user_id"))
    return index, names, aliases
