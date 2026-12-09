#!/usr/bin/env python3
"""Auditor determinista del harness de arena-talento (sin LLM, sin red, sin BD).

Aplica `harness/standards/ui_contract.json` a las plantillas y vistas. Es un *ratchet*: las violaciones que ya
existían se congelan en `harness/baseline.json`; el auditor FALLA (exit 1) si alguna regla tiene MÁS violaciones
que su base en un archivo (o un archivo nuevo con cualquiera). Así lo nuevo nace limpio y lo viejo solo baja.

    python scripts/harness_audit.py                  # auditoría completa contra la base
    python scripts/harness_audit.py --paths a.html   # solo esos archivos (hook de edición)
    python scripts/harness_audit.py --update-baseline  # re-congela (solo si BAJA o se acepta explícitamente)
    python scripts/harness_audit.py --json           # salida máquina (la usa harness/evals/run_evals.py)

Fuente: patrón «harness engineering» (awesome-harness-engineering): verificación determinista como compuerta,
independiente del agente que escribe el código («no dejes que el agente califique su propia tarea»).
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "harness" / "standards" / "ui_contract.json"
BASELINE = ROOT / "harness" / "baseline.json"
REPORT = ROOT / "harness" / "reports" / "last.json"


def load_contract() -> dict:
    return json.loads(CONTRACT.read_text(encoding="utf-8"))


def iter_files(contract: dict, only: list[str] | None):
    seen = set()
    for pattern in contract["scan"]:
        for path in ROOT.glob(pattern):
            rel = path.relative_to(ROOT).as_posix()
            if rel in seen or not path.is_file():
                continue
            if any(fnmatch.fnmatch(rel, ex) for ex in contract.get("exclude", [])):
                continue
            if only is not None and rel not in only:
                continue
            seen.add(rel)
            yield rel, path


def check_file(rel: str, text: str, rules: list[dict]) -> list[dict]:
    found = []
    for rule in rules:
        if rule.get("kind") != "regex":
            continue
        if not any(fnmatch.fnmatch(rel, g) for g in rule["files"]):
            continue
        if any(fnmatch.fnmatch(rel, g) for g in rule.get("skip_files", [])):
            continue
        flags = re.S if rule.get("dotall") else 0
        for m in re.finditer(rule["pattern"], text, flags):
            line = text.count("\n", 0, m.start()) + 1
            found.append({"rule": rule["id"], "file": rel, "line": line, "excerpt": m.group(0)[:90].replace("\n", " ")})
    return found


def check_required(contract: dict, only: list[str] | None) -> list[dict]:
    """Reglas `must_contain`: ciertos archivos DEBEN incluir un texto (p. ej. el botón de crear de cada CRUD)."""
    found = []
    for rule in contract["rules"]:
        if rule.get("kind") != "must_contain":
            continue
        for rel in rule["files"]:
            if only is not None and rel not in only:
                continue
            path = ROOT / rel
            if not path.exists():
                found.append({"rule": rule["id"], "file": rel, "line": 1, "excerpt": "archivo del contrato no existe"})
            elif rule["needle"] not in path.read_text(encoding="utf-8"):
                found.append({"rule": rule["id"], "file": rel, "line": 1, "excerpt": f"falta «{rule['needle']}»"})
    return found


def audit(only: list[str] | None = None) -> list[dict]:
    contract = load_contract()
    violations = check_required(contract, only)
    for rel, path in iter_files(contract, only):
        violations += check_file(rel, path.read_text(encoding="utf-8", errors="replace"), contract["rules"])
    return violations


def counts(violations: list[dict]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for v in violations:
        out[v["rule"]][v["file"]] += 1
    return {r: dict(files) for r, files in out.items()}


def regressions(violations: list[dict], base: dict) -> list[str]:
    msgs = []
    contract = load_contract()
    strict = {r["id"] for r in contract["rules"] if r.get("strict")}
    for rule, files in counts(violations).items():
        for rel, n in files.items():
            allowed = 0 if rule in strict else base.get(rule, {}).get(rel, 0)
            if n > allowed:
                sample = next(v for v in violations if v["rule"] == rule and v["file"] == rel)
                msgs.append(f"{rule} {rel}:{sample['line']}  ({n} > base {allowed})  {sample['excerpt']}")
    return msgs


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--paths", nargs="*")
    ap.add_argument("--update-baseline", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    only = [p.replace("\\", "/") for p in args.paths] if args.paths else None
    violations = audit(only)

    if args.update_baseline:
        contract = load_contract()
        strict = {r["id"] for r in contract["rules"] if r.get("strict")}
        data = {r: f for r, f in counts(violations).items() if r not in strict}
        BASELINE.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        print(f"Base congelada: {sum(len(f) for f in data.values())} archivos en {len(data)} reglas.")
        return 0

    base = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}
    bad = regressions(violations, base)
    if only is None:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps({"total": len(violations), "regressions": bad, "by_rule": counts(violations)},
                                     indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps({"violations": violations, "regressions": bad}, ensure_ascii=False))
    elif bad:
        print(f"HARNESS: {len(bad)} regresión(es) contra el estándar (DESIGN_SYSTEM.md §6 / skill arena-crud-screen):")
        for m in bad:
            print("  ✗", m)
        print("Corrige el archivo (no actualices la base para esconderlo). Regla → harness/standards/ui_contract.json")
    else:
        print(f"HARNESS OK: {len(violations)} violaciones históricas congeladas, 0 nuevas.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
