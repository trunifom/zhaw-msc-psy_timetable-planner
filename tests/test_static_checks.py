"""
Static safety net (2026-12 audit): undefined names, unused imports/variables.

Python only notices an undefined name when that line runs, and a Streamlit
page has many branches that no test reaches. Ruff's Pyflakes rules (`F`) find
such slips without executing anything - the main protection when long
functions are split up. Skipped when ruff is not installed (it is a developer
tool, deliberately not in requirements.txt).
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _ruff_command() -> list[str] | None:
    for command in ([sys.executable, "-m", "ruff"], [shutil.which("ruff") or ""], ["python", "-m", "ruff"]):
        if not command[0]:
            continue
        try:
            if subprocess.run([*command, "--version"], capture_output=True, timeout=30).returncode == 0:
                return command
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def test_no_pyflakes_findings_in_src_and_tests():
    command = _ruff_command()
    if command is None:
        pytest.skip("ruff is not installed")
    result = subprocess.run(
        [*command, "check", "--select", "F", "--output-format", "concise", "--no-cache", "src", "tests"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
