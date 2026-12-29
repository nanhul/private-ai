import subprocess
import sys


def test_server_lock_excludes_other_processes_and_releases_on_exit(tmp_path):
    code = (
        "import os,sys;"
        "from private_ai.data_lock import acquire_server_lock;"
        "acquire_server_lock(sys.argv[1]);"
        "print('locked',flush=True);"
        "sys.stdin.readline();os._exit(0)"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    probe = (
        "import sys;from private_ai.data_lock import acquire_server_lock;"
        "acquire_server_lock(sys.argv[1])"
    )
    try:
        assert holder.stdout.readline().strip() == "locked"
        blocked = subprocess.run(
            [sys.executable, "-c", probe, str(tmp_path)], capture_output=True, timeout=10,
        )
        assert blocked.returncode != 0
        assert b"Another assistant" in blocked.stderr
        other = tmp_path / "other"
        other.mkdir()
        subprocess.run([sys.executable, "-c", probe, str(other)], check=True, timeout=10)
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(timeout=10)
        subprocess.run([sys.executable, "-c", probe, str(tmp_path)], check=True, timeout=10)
    finally:
        if holder.poll() is None:
            holder.kill()
        holder.wait(timeout=10)
        holder.stdin.close()
        holder.stdout.close()
