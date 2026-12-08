"""Copia la clave de Anthropic del CRM (cifrada en su BD) a Impacto Arena, sin imprimirla jamás.

Uso (lo corres tú, porque lee los secretos de producción del CRM):
    .\\.venv\\Scripts\\python.exe scripts/copy_anthropic_key_from_crm.py

Qué hace:
1. Lee ~/.config/arenacrm/vercel_production.env (parseo literal; algunos valores traen `$`).
2. Se conecta de solo lectura al esquema "crm-app" y lee la fila de `agents_aiprovidercredential`.
3. La descifra con la FIELD_ENCRYPTION_KEY del CRM y la guarda cifrada (con la llave de Talento) en la
   configuración de Impacto Arena de esta app (la BD local de Talento es producción).
Nunca escribe la clave en pantalla, archivos ni logs.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")


def load_env(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def main() -> int:
    import psycopg
    from cryptography.fernet import Fernet

    env_path = Path.home() / ".config" / "arenacrm" / "vercel_production.env"
    if not env_path.exists():
        print("No encuentro", env_path)
        return 1
    env = load_env(env_path)
    dsn = env.get("DATABASE_URL_UNPOOLED") or env.get("DATABASE_URL")
    enc_key = env.get("FIELD_ENCRYPTION_KEY")
    if not dsn or not enc_key:
        print("Faltan DATABASE_URL_UNPOOLED o FIELD_ENCRYPTION_KEY en el archivo del CRM.")
        return 1
    with psycopg.connect(dsn, options='-c search_path="crm-app",public -c default_transaction_read_only=on') as conn:
        row = conn.execute(
            "select encrypted_api_key from agents_aiprovidercredential where provider = 'anthropic'"
        ).fetchone()
    if not row or not row[0]:
        print("El CRM no tiene una clave de Anthropic guardada.")
        return 1
    raw = Fernet(enc_key.encode()).decrypt(row[0].encode("ascii")).decode("utf-8")

    import django

    django.setup()
    from apps.core.services import arena_attendance_ai_config as cfg

    cfg.save(api_key=raw, model=cfg.get_model())
    st = cfg.status()
    print(f"Listo: clave guardada en Impacto Arena (termina en …{st['last4']}; modelo {st['model']}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
