#!/usr/bin/env python3
"""PostToolUse (Write|Edit): audita SOLO el archivo recién editado contra harness/standards/ui_contract.json.

Si hay regresión, devuelve la violación al agente en el mismo turno (exit 2 → stderr se muestra al modelo) para que
la corrija antes de seguir. Es el «sensor» inmediato; el Stop hook y CI son las compuertas finales.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
try:
    payload = json.load(sys.stdin)
except Exception:
    sys.exit(0)
path = (payload.get("tool_input") or {}).get("file_path", "")
if not path:
    sys.exit(0)
try:
    rel = Path(path).resolve().relative_to(ROOT).as_posix()
except ValueError:
    sys.exit(0)
if not (rel.startswith("templates/") and rel.endswith(".html")) and not (rel.startswith("apps/") and "/views" in rel and rel.endswith(".py")):
    sys.exit(0)
res = subprocess.run([sys.executable, "scripts/harness_audit.py", "--paths", rel], cwd=ROOT, capture_output=True,
                     text=True, encoding="utf-8", errors="replace")
if res.returncode != 0:
    print(res.stdout.strip(), file=sys.stderr)
    sys.exit(2)
