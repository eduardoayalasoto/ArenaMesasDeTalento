"""Clave y modelo de la IA configurables desde «Administración → Configuración» (spec 012).

La clave se cifra con Fernet (derivada de SECRET_KEY), no se muestra completa y nunca se registra en logs.
Prioridad: lo capturado en el panel; si está vacío, la variable de entorno `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL`.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(("arena-impact-ai|" + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _row():
    from apps.arena_impact.models import AIConfig

    return AIConfig.objects.first()


def get_api_key() -> str:
    row = _row()
    if row and row.api_key_enc:
        try:
            return _fernet().decrypt(row.api_key_enc.encode()).decode()
        except InvalidToken:
            return ""  # SECRET_KEY cambió: hay que volver a capturarla
    return settings.ANTHROPIC_API_KEY


def get_model() -> str:
    row = _row()
    return (row.model if row and row.model else settings.ANTHROPIC_MODEL).strip()


def status() -> dict:
    """Para la pantalla: sin exponer la clave."""
    row = _row()
    from_panel = bool(row and row.api_key_enc)
    return {
        "has_key": bool(get_api_key()),
        "source": "panel" if from_panel else ("entorno" if settings.ANTHROPIC_API_KEY else ""),
        "last4": row.key_last4 if from_panel else (settings.ANTHROPIC_API_KEY[-4:] if settings.ANTHROPIC_API_KEY else ""),
        "model": get_model(),
        "env_model": settings.ANTHROPIC_MODEL,
    }


def save(*, api_key: str = "", model: str = "", clear_key: bool = False, user=None) -> None:
    """Guarda el modelo y, si se envía, la clave (cifrada). Clave vacía = conservar la actual."""
    from apps.arena_impact.models import AIConfig

    row = AIConfig.objects.first() or AIConfig()
    row.model = model.strip()
    api_key = api_key.strip()
    if clear_key:
        row.api_key_enc, row.key_last4 = "", ""
    elif api_key:
        row.api_key_enc = _fernet().encrypt(api_key.encode()).decode()
        row.key_last4 = api_key[-4:]
    row.updated_by = user
    row.save()
