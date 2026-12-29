import subprocess
import sys
from pathlib import Path

from private_ai import data_lock


def test_preflight_observes_lifetime_lock(tmp_path):
    assert data_lock.available(tmp_path)
    script = ("from private_ai.data_lock import acquire_server_lock; "
              "import sys; acquire_server_lock(sys.argv[1]); "
              "print('locked', flush=True); sys.stdin.readline()")
    root = Path(__file__).resolve().parents[1]
    with subprocess.Popen([sys.executable, "-c", script, str(tmp_path)], cwd=root,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        try:
            assert child.stdout.readline().strip() == "locked"
            assert not data_lock.available(tmp_path)
        finally:
            child.communicate("\n", timeout=10)
    assert data_lock.available(tmp_path)
