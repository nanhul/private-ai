"""Sample TCP endpoints of the local service process trees during a synthetic test."""
import ipaddress
import json
import os
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parents[2]
flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def output(args):
    return subprocess.check_output(args, text=True, errors="replace", timeout=20,
                                   creationflags=flags)


def endpoint(value):
    host = value.rsplit(":", 1)[0].strip("[]").split("%")[0]
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def connections():
    rows = []
    for line in output(["netstat", "-ano", "-p", "tcp"]).splitlines():
        fields = line.split()
        if len(fields) == 5 and fields[0] == "TCP" and fields[4].isdigit():
            rows.append((fields[1], fields[2], fields[3], int(fields[4])))
    return rows


def service_tree(rows):
    roots = {pid for local, remote, state, pid in rows
             if remote.endswith(":0") and local.rsplit(":", 1)[-1] in ("8765", "8088", "11435")}
    command = ("Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId "
               "| ConvertTo-Json -Compress")
    processes = json.loads(output(["powershell", "-NoProfile", "-Command", command]))
    while True:
        expanded = roots | {p["ProcessId"] for p in processes if p["ParentProcessId"] in roots}
        if expanded == roots:
            return roots
        roots = expanded


if os.name != "nt":
    raise SystemExit("Windows is required")
initial = connections()
if not all(any(r.endswith(":0") and l.rsplit(":", 1)[-1] == port for l, r, s, _ in initial)
           for port in ("8765", "8088", "11435")):
    raise SystemExit("Start the deployment with --webui first")
tracked = service_tree(initial)
samples, external = 0, set()
proc = subprocess.Popen([sys.executable, "-m", "tools.evaluation.benchmark", "qwen3.5:9b-q4_K_M",
                         "--quick", "--output", str(root / "data" / "network-benchmark.json")],
                        cwd=root, stdout=subprocess.DEVNULL, creationflags=flags)
try:
    while True:
        rows = connections()
        tracked |= service_tree(rows)
        samples += 1
        for _, remote, state, pid in rows:
            address = endpoint(remote)
            if pid in tracked and not remote.endswith(":0") and address and not (
                    address.is_loopback or address.is_unspecified):
                external.add((pid, remote, state))
        if proc.poll() is not None:
            break
        time.sleep(1)
finally:
    if proc.poll() is None:
        proc.terminate()
        proc.wait()
report = {"samples": samples, "external_tcp": sorted(external), "benchmark_exit": proc.returncode,
          "scope": "Sampled service TCP connections during synthetic inference. Excludes browser, "
                   "Thunderbird, UDP and connections between samples."}
(root / "data" / "network-audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report, indent=2))
