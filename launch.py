"""Supervise local services. Only stop processes started by this launcher."""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from private_ai.ports import assistant_port, available, suggest, validate_port
from private_ai.startup_status import StartupError, StartupStatus

SERVICE_TIMEOUT = 120


def parse_args(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--webui", action="store_true", help="Also start Open WebUI")
    parser.add_argument("--demo", action="store_true", help="Use synthetic email")
    parser.add_argument("--desktop", action="store_true", help="Require owned assistant for desktop startup")
    parser.add_argument("--assistant-port", type=validate_port, help="Loopback assistant port")
    parser.add_argument("--startup-status-file", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--desktop-stop-file", type=Path, help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def system_error(exc):
    """Include a numeric OS error, without exposing command lines or paths."""
    code = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
    return f" (OS error {code})" if isinstance(code, int) else ""


def stop_supervised(child):
    """Stop the retained child handle. The Windows job closes at supervisor exit."""
    if os.name == "nt":
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=15)
    else:
        from private_ai.process_util import stop_tree
        stop_tree(child)


class Supervisor:
    def __init__(self, root, logdir, reporter, status_fn, stop_fn, stop_file=None):
        self.root = root
        self.logdir = logdir
        self.reporter = reporter
        self.status = status_fn
        self.stop = stop_fn
        self.stop_file = stop_file
        self.children = []
        self.logs = []

    def check_stop(self):
        if self.stop_file and self.stop_file.exists():
            raise KeyboardInterrupt

    def ready(self, name):
        state = self.status(name)
        if state == "conflict":
            raise StartupError(f"Der Port für {name} wird von einem unerwarteten Dienst verwendet.", name)
        return state == "ready"

    def start(self, name, command, env=None):
        self.check_stop()
        self.reporter.publish(name, message=f"{name} wird gestartet.", timeout_seconds=SERVICE_TIMEOUT)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            log = (self.logdir / (name + ".log")).open("a", encoding="utf-8")
            self.logs.append(log)
            child = subprocess.Popen(command, cwd=self.root, env=env, stdout=log, stderr=log,
                                     creationflags=flags)
        except FileNotFoundError as exc:
            hint = " Prüfe, ob Ollama installiert und im PATH ist." if name == "ollama" else ""
            raise StartupError(f"Die Programmdatei für {name} wurde nicht gefunden.{hint}", name,
                               log_name=name) from exc
        except OSError as exc:
            raise StartupError(f"{name} konnte nicht gestartet werden{system_error(exc)}.", name,
                               log_name=name) from exc
        self.children.append((name, child))
        return child

    def wait(self, name):
        child = next((child for n, child in reversed(self.children) if n == name), None)
        if child is None:
            raise StartupError(f"Für {name} wurde kein Startprozess gefunden.", name)
        deadline = time.monotonic() + SERVICE_TIMEOUT
        while True:
            self.check_stop()
            exit_code = child.poll()
            if exit_code is not None:
                raise StartupError(f"{name} wurde beim Start beendet (Code {exit_code}).",
                                   name, exit_code, name)
            state = self.status(name)
            # A service may bind its port before its health endpoint is ready.
            # Only tolerate this while the process we started remains alive.
            exit_code = child.poll()
            if exit_code is not None:
                raise StartupError(f"{name} wurde beim Start beendet (Code {exit_code}).",
                                   name, exit_code, name)
            if state == "ready":
                return
            if time.monotonic() >= deadline:
                raise StartupError(f"{name} wurde nicht rechtzeitig bereit.", name, log_name=name)
            self.reporter.publish(name, message=f"Auf {name} wird gewartet.",
                                  timeout_seconds=SERVICE_TIMEOUT)
            time.sleep(min(1, max(0, deadline - time.monotonic())))

    def close(self):
        for name, child in reversed(self.children):
            try:
                self.stop(child)
            except (OSError, subprocess.SubprocessError) as exc:
                print(f"{name} konnte nicht beendet werden{system_error(exc)}.", file=sys.stderr)
        for log in self.logs:
            log.close()


def select_port(args):
    port = args.assistant_port if args.assistant_port is not None else assistant_port()
    if args.assistant_port is None and not available(port):
        os.environ["LOCAL_AI_ASSISTANT_PORT"] = str(port)
        from private_ai.service_probe import status
        if status("assistant") == "ready":
            raise StartupError(f"Private AI läuft bereits auf Port {port}.", "initializing")
        alternate = suggest()
        if alternate is None:
            raise StartupError("Der Assistent-Port ist belegt und kein Ersatzport ist verfügbar.", "initializing")
        if not sys.stdin or not sys.stdin.isatty():
            raise StartupError(f"Port {port} ist belegt. Wähle --assistant-port {alternate}.",
                               "initializing")
        answer = input(f"Assistant port {port} is occupied. Use {alternate}? [y/N] ")
        if answer.strip().lower() not in ("y", "yes", "j", "ja"):
            raise StartupError("Der Start wurde abgebrochen.", "initializing")
        port = alternate
    os.environ["LOCAL_AI_ASSISTANT_PORT"] = str(port)
    return port


def run(args, reporter):
    # Import application dependencies after the initial status is available.
    try:
        from private_ai import core
    except OSError as exc:
        raise StartupError("Das Datenverzeichnis konnte nicht vorbereitet werden. "
                           "Prüfe, ob es vorhanden und beschreibbar ist.", "initializing") from exc
    from private_ai.data_lock import wait_status
    from private_ai.desktop_guard import ensure_assistant
    from private_ai.service_probe import status
    from private_ai.windows_job import enable_crash_cleanup

    lock_state = wait_status(core.DATA)
    if lock_state == "busy":
        raise StartupError("Ein anderer Assistent verwendet das Datenverzeichnis. "
                           "Beende ihn im ursprünglichen Startfenster und versuche es erneut.")
    if lock_state != "available":
        raise StartupError("Die Datensperre konnte nicht geprüft werden. Prüfe, ob das "
                           "Datenverzeichnis vorhanden und beschreibbar ist.")
    port = select_port(args)
    logdir = core.DATA / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    models = core.DATA / "models"
    models.mkdir(parents=True, exist_ok=True)
    supervisor = Supervisor(core.ROOT, logdir, reporter, status, stop_supervised, args.desktop_stop_file)
    try:
        try:
            enable_crash_cleanup()
        except OSError as exc:
            raise StartupError(f"Die Windows-Prozessbereinigung konnte nicht eingerichtet werden{system_error(exc)}.",
                               "initializing") from exc
        reporter.publish("ollama", message="Ollama wird geprüft.", timeout_seconds=SERVICE_TIMEOUT)
        if not supervisor.ready("ollama"):
            supervisor.start("ollama", ["ollama", "serve"], {
                **os.environ, "OLLAMA_HOST": "127.0.0.1:11435",
                "OLLAMA_NO_CLOUD": "1", "OLLAMA_MODELS": str(models),
            })
            supervisor.wait("ollama")
        reporter.publish("assistant", message="Der Assistent wird geprüft.", timeout_seconds=SERVICE_TIMEOUT)
        ensure_assistant(
            args.desktop, supervisor.ready, supervisor.start, supervisor.wait,
            [sys.executable, str(core.ROOT / "run.py"), "--port", str(port)] + (["--demo"] if args.demo else []),
            {**os.environ, "LOCAL_AI_OFFLINE_GUARD": "1",
             "PYTHONPATH": str(core.ROOT / "local_guard") + os.pathsep + os.environ.get("PYTHONPATH", "")},
        )
        if args.webui:
            reporter.publish("webui", message="Open WebUI wird geprüft.", timeout_seconds=SERVICE_TIMEOUT)
            webui_ready = supervisor.ready("webui")
            if webui_ready and port != 8765:
                raise StartupError("Die laufende Open-WebUI-Instanz kann für diesen Port nicht geprüft werden. "
                                   "Beende sie im ursprünglichen Startfenster.", "webui")
            if not webui_ready:
                import runpy
                config = runpy.run_path(str(core.ROOT / "start_webui.py"))
                command, env = config["configuration"]()
                supervisor.start("webui", command, env)
                supervisor.wait("webui")
        print(f"Assistant: http://127.0.0.1:{port}", flush=True)
        if args.webui:
            print("Open WebUI: http://127.0.0.1:8088", flush=True)
        print("Press Ctrl+C to stop services started by this launcher.", flush=True)
        reporter.publish("ready", state="ready", message="Private AI ist bereit.")
        while True:
            supervisor.check_stop()
            time.sleep(2)
            for name, child in supervisor.children:
                if child.poll() is not None:
                    raise StartupError(f"{name} wurde beendet (Code {child.returncode}).", name,
                                       child.returncode, name)
    finally:
        supervisor.close()


def main(argv=None):
    args = parse_args(argv)
    reporter = StartupStatus(args.startup_status_file)
    try:
        reporter.publish(message="Private AI wird vorbereitet.")
        run(args, reporter)
    except KeyboardInterrupt:
        if not reporter.finished:
            try:
                reporter.fail(StartupError("Der Start wurde abgebrochen."))
            except OSError:
                pass
        return 0
    except Exception as exc:
        if isinstance(exc, StartupError):
            error = exc
        else:
            error = StartupError(f"Der Start ist fehlgeschlagen ({type(exc).__name__}){system_error(exc)}.")
        if not reporter.finished:
            try:
                reporter.fail(error)
            except OSError:
                pass
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
