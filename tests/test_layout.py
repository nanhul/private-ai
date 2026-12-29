import os
import subprocess
import sys
from pathlib import Path

import pytest

from private_ai import core


ROOT = Path(__file__).resolve().parents[1]


def test_runtime_paths_stay_rooted_at_project():
    assert core.ROOT == ROOT
    assert (core.ROOT / "web" / "index.html").is_file()
    assert (core.ROOT / "local_guard" / "sitecustomize.py").is_file()


@pytest.mark.parametrize("module", [
    "tools.evaluation.benchmark",
    "tools.evaluation.decision_benchmark",
])
def test_evaluation_help_is_available_from_project_root(module):
    result = subprocess.run(
        [sys.executable, "-m", module, "--help"], cwd=ROOT,
        env=os.environ.copy(), capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout.lower()
