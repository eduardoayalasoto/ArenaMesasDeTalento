#!/usr/bin/env python3
"""Meta-evaluación del harness: ¿el auditor atrapa lo que debe y deja pasar lo bueno? (determinista, sin LLM).

Cada caso de cases.jsonl enfrenta un fixture (bueno o malo) al contrato y compara las reglas disparadas con
`expect_rules`. Si alguien debilita una regla del contrato, un caso «malo» deja de dispararla y este eval falla.
    python harness/evals/run_evals.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import harness_audit as ha  # noqa: E402


def run() -> list[str]:
    rules = ha.load_contract()["rules"]
    failures = []
    for line in (HERE / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        text = (HERE / "fixtures" / case["fixture"]).read_text(encoding="utf-8")
        fired = sorted({v["rule"] for v in ha.check_file(case["as_path"], text, rules)})
        if fired != sorted(case["expect_rules"]):
            failures.append(f"{case['id']}: esperaba {sorted(case['expect_rules'])} y disparó {fired}")
    return failures


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    bad = run()
    print("EVALS OK" if not bad else "EVALS FALLAN:\n  " + "\n  ".join(bad))
    sys.exit(1 if bad else 0)
