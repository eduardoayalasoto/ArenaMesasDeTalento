"""El harness es parte de la suite: el contrato se cumple y el auditor sigue atrapando lo que debe."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def test_harness_audit_has_no_regressions():
    res = _run("scripts/harness_audit.py")
    assert res.returncode == 0, res.stdout


def test_harness_evals_catch_known_bad_fixtures():
    res = _run("harness/evals/run_evals.py")
    assert res.returncode == 0, res.stdout
