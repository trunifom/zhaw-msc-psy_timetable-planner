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


# Streamlit parameters that newer releases deprecate or drop. Streamlit
# Community Cloud always installs the newest Streamlit (requirements.txt has
# only a lower bound), while the local conda env is older - so a parameter
# that still works locally can raise a TypeError on the server
# (2026-12-17: `use_container_width` printed "will be removed after
# 2025-12-31" on every chart).
DEPRECATED_STREAMLIT_ARGS = ("use_container_width",)


def test_no_deprecated_streamlit_arguments_in_src():
    hits = [
        f"{path.relative_to(ROOT)}:{number}"
        for path in sorted((ROOT / "src").glob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if any(f"{arg}=" in line for arg in DEPRECATED_STREAMLIT_ARGS)
    ]
    assert not hits, f"deprecated Streamlit arguments (use width='stretch'/'content'): {hits}"
