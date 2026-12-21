"""Installed Windows runtime. Never accept a password in argv or the environment."""
from __future__ import annotations

import argparse
import http.client
import json
import logging
import logging.handlers
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INI = ROOT / "app" / "alembic.ini"
FRONTEND = ROOT / "frontend"
PORT = 8000
BASE = f"http://127.0.0.1:{PORT}/"
TASK = "ChurchCityKids-Server"
MARKER = "managed-v1"


def task(action: str, data: Path, *, autostart: bool = False) -> None:
    powershell = Path(os.environ["SystemRoot"]) / (
        "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    command = [
        str(powershell), "-NoProfile", "-NonInteractive",
        "-ExecutionPolicy", "Bypass", "-File",
        str(ROOT / "tools" / "windows_task.ps1"),
        "-Action", action, "-AppDir", str(ROOT), "-DataDir", str(data),
    ]
    if autostart:
        command.append("-AutoStart")
    result = subprocess.run(
        command, check=False, timeout=90,
        creationflags=subprocess.CREATE_NO_WINDOW,
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"PowerShell action {action} failed "
            f"(exit {result.returncode}).\\n"
            f"STDOUT: {result.stdout.decode(errors='replace')}\\n"
            f"STDERR: {result.stderr.decode(errors='replace')}"
        )


def port_free() -> None:
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", PORT))


def healthy() -> bool:
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=1)
    try:
        conn.request("GET", "/health")
        response = conn.getresponse()
        return (
            response.status == 200
            and response.getheader("X-ChurchCityKids-Instance") == MARKER
            and json.loads(response.read(4096)) == {"status": "ok"}
        )
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def wait_healthy(timeout: float = 45) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if healthy():
            return
        time.sleep(0.4)
    raise RuntimeError("Servidor local nao respondeu. Consulte os logs.")


def decode_line(stream) -> str:
    # ASCII hex of UTF-16LE code units; no encoding-dependent console lookup.
    line = stream.readline(8193)
    if not line.endswith(b"\n") or len(line) > 8192:
        raise ValueError("Invalid credential input.")
    return bytes.fromhex(line.decode("ascii").strip()).decode("utf-16-le")


def bootstrap(data: Path) -> None:
    from church_city_kids.production import (
        admin_state, bootstrap_initial_admin, configure_database,
    )

    username = decode_line(sys.stdin.buffer)
    password = decode_line(sys.stdin.buffer)
    if not 12 <= len(password) <= 256 or not 1 <= len(username.strip()) <= 100:
        raise ValueError("Invalid credentials.")
    if not bootstrap_initial_admin(data, INI, username, password):
        raise RuntimeError("Administrator already exists; credentials preserved.")
    if not admin_state(configure_database(data))[1]:
        raise RuntimeError("Administrator unavailable.")


def serve(data: Path) -> None:
    import msvcrt

    import uvicorn
    from church_city_kids.production import require_ready
    from church_city_kids.production_frontend import ProductionFrontend

    # Exclusive process lock, automatically released by Windows on process exit.
    with (data / "server.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            stop = data / "stop.request"
            if stop.exists():
                raise RuntimeError("Pending stop request.")
            logs = data / "logs"
            logs.mkdir(exist_ok=True)
            handler = logging.handlers.RotatingFileHandler(
                logs / "server.log", maxBytes=2_000_000, backupCount=3,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s: %(message)s"
            ))
            logging.basicConfig(level=logging.INFO, handlers=[handler])
            frontend = require_ready(data, INI, FRONTEND)
            from church_city_kids.api.main import app

            server = uvicorn.Server(uvicorn.Config(
                ProductionFrontend(app, frontend), host="127.0.0.1",
                port=PORT, workers=1, reload=False, proxy_headers=False,
                lifespan="on", access_log=False, log_config=None,
                headers=[("X-ChurchCityKids-Instance", MARKER)],
                timeout_graceful_shutdown=25,
            ))
            done = threading.Event()

            def watch() -> None:
                while not done.wait(0.25):
                    if stop.exists():
                        server.should_exit = True
                        return

            watcher = threading.Thread(target=watch, daemon=True)
            watcher.start()
            try:
                server.run()
                if not server.started or not stop.exists():
                    raise RuntimeError("Server exited unexpectedly.")
            finally:
                done.set()
                watcher.join(timeout=2)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def show_error() -> None:
    import ctypes

    ctypes.windll.user32.MessageBoxW(
        None, "Não foi possível iniciar o sistema. Solicite ajuda ao administrador.",
        "Church City Kids", 0x10,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=(
        "prepare", "inspect", "bootstrap-stdin", "configure-task",
        "serve-managed", "stop-task", "launch",
    ))
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--autostart", action="store_true")
    args = parser.parse_args()
    data = args.data_dir.absolute()
    try:
        if args.action == "prepare":
            # Refuse an existing task before touching any data.
            task("preflight", data)
            port_free()
            task("protect", data)
            from church_city_kids.production import prepare_database
            prepare_database(data, INI)
        elif args.action == "inspect":
            from church_city_kids.production import (
                admin_state, configure_database, require_current_schema, require_key,
            )
            db = configure_database(data)
            require_current_schema(db, INI)
            require_key(db)
            exists, active = admin_state(db)
            return 0 if active else (1 if exists else 10)
        elif args.action == "bootstrap-stdin":
            bootstrap(data)
        elif args.action == "configure-task":
            from church_city_kids.production import require_ready
            require_ready(data, INI, FRONTEND)
            task("preflight", data)
            port_free()
            (data / "stop.request").unlink(missing_ok=True)
            task("register", data, autostart=args.autostart)
            try:
                task("start", data)
                wait_healthy()
            except Exception:
                task("stop", data)
                raise
        elif args.action == "serve-managed":
            serve(data)
        elif args.action == "stop-task":
            task("stop", data)
        elif args.action == "launch":
            from webbrowser import open as open_browser
            # Even if HTTP is ready, require the registered task to be ours.
            task("start", data)
            wait_healthy()
            if not open_browser(BASE):
                raise RuntimeError("Cannot open browser.")
    except Exception as exc:
        # Never print exception details from credential handling.
        if args.action == "launch":
            show_error()
        elif args.action == "bootstrap-stdin":
            print("Administrator could not be created.", file=sys.stderr)
        else:
            logging.error("%s failed: %s", args.action, exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
