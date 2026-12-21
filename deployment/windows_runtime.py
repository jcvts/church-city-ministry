"""Installed Windows runtime. Never accept a password in argv or the environment."""
from __future__ import annotations

import argparse
import http.client
import hashlib
import ipaddress
import ssl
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
from dataclasses import replace
from uuid import uuid4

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


def port_free(host: str = "127.0.0.1", port: int = PORT) -> None:
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, port))


def healthy(settings=None) -> bool:
    if settings is not None and settings.mode == "lan":
        from church_city_kids.production_network import client_context
        conn = http.client.HTTPSConnection(
            settings.host, settings.port, context=client_context(ROOT, settings), timeout=2,
        )
    else:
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


def wait_healthy(timeout: float = 45, *, settings=None) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if healthy(settings):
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
    from church_city_kids.production_network import LanBoundary, load_settings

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

            settings = load_settings(ROOT)
            application = ProductionFrontend(app, frontend)
            tls = {}
            if settings.mode == "lan":
                lan_call("check", settings)
                application = LanBoundary(application, settings)
                private = settings.private_dir(data)
                tls = {
                    "ssl_certfile": str(private / "server.pem"),
                    "ssl_keyfile": str(private / "server-key.pem"),
                    "ssl_version": ssl.PROTOCOL_TLS_SERVER,
                }

            server = uvicorn.Server(uvicorn.Config(
                application, host=settings.host,
                port=settings.port, workers=1, reload=False, proxy_headers=False,
                lifespan="on", access_log=False, log_config=None,
                headers=[("X-ChurchCityKids-Instance", MARKER)],
                timeout_graceful_shutdown=25, **tls,
            ))
            done = threading.Event()

            def watch() -> None:
                next_check = time.monotonic() + 15
                while not done.wait(0.25):
                    if stop.exists():
                        server.should_exit = True
                        return
                    if settings.mode == "lan" and time.monotonic() >= next_check:
                        try:
                            lan_call("check", settings, timeout=8)
                        except Exception:
                            logging.exception("Private network check failed; stopping HTTPS.")
                            server.should_exit = True
                            return
                        next_check = time.monotonic() + 15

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


def lan_call(action, settings=None, *, timeout=30):
    powershell = Path(os.environ["SystemRoot"]) / (
        "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    command = [
        str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
        "Bypass", "-File", str(ROOT / "tools" / "windows_lan.ps1"),
        "-Action", action, "-AppDir", str(ROOT),
    ]
    if settings is not None:
        command += [
            "-Address", settings.address, "-Network", settings.network,
            "-Mask", str(ipaddress.IPv4Network(settings.network).netmask),
            "-Adapter", settings.adapter,
        ]
    result = subprocess.run(
        command, capture_output=True, check=False, timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Network action {action} failed: "
            + result.stderr.decode("utf-8", errors="replace")
        )
    return result.stdout.decode("utf-8-sig").strip()


def candidates():
    from church_city_kids.production_network import validate_network
    entries = json.loads(lan_call("list"))
    result = []
    for entry in entries:
        try:
            network = str(ipaddress.IPv4Network(
                f"{entry['address']}/{entry['mask']}", strict=False
            ))
            validate_network(entry["address"], network)
        except (KeyError, ValueError):
            continue
        result.append({**entry, "network": network})
    return result


def require_admin(data):
    import ctypes
    expected = Path(os.environ["ProgramData"]) / "ChurchCityKids"
    if not ctypes.windll.shell32.IsUserAnAdmin() or data != expected:
        raise RuntimeError("Configuração exige autorização do administrador do Windows.")


def apply_network(data, candidate=None):
    import msvcrt
    require_admin(data)
    with (data / "network-config.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            return change_network(data, candidate)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def change_network(data, candidate):
    from church_city_kids.production_network import (
        NetworkSettings, identity_valid, issue_identity, load_settings, save_settings,
    )
    require_admin(data)
    old = load_settings(ROOT)
    if candidate is None:
        new = replace(old, mode="local")
    else:
        if candidate not in candidates():
            raise RuntimeError("Rede selecionada não está mais disponível.")
        new = NetworkSettings(
            mode="lan", address=candidate["address"], network=candidate["network"],
            adapter=candidate["adapter"], identity=uuid4().hex,
        )
        if (old.address, old.network, old.adapter) == (
            new.address, new.network, new.adapter
        ) and identity_valid(data, ROOT, old):
            new = replace(new, identity=old.identity)
        else:
            issue_identity(data, ROOT, new)

    # Do not mutate configuration or rules until the old task has stopped.
    task("pause", data)
    try:
        if old.mode == "lan" or new.mode == "lan":
            lan_call("remove")
        port_free(new.host, new.port)
        if new.mode == "lan":
            lan_call("allow", new)
        save_settings(ROOT, new)
        task("resume", data)
        wait_healthy(settings=new)
    except Exception as original:
        logging.exception("Network reconfiguration failed; restoring previous mode.")
        try:
            task("pause", data)
            if old.mode == "lan" or new.mode == "lan":
                lan_call("remove")
            save_settings(ROOT, old)
            if old.mode == "lan":
                lan_call("allow", old)
            task("resume", data)
            wait_healthy(settings=old)
        except Exception as rollback:
            # Never fall back to unencrypted LAN or leave a failed new listener active.
            try:
                task("pause", data)
            except Exception:
                logging.exception("Could not pause server during recovery.")
            raise RuntimeError(
                "Não foi possível restaurar o modo anterior. "
                "Solicite suporte antes de retomar o servidor."
            ) from rollback
        raise RuntimeError("Alteração cancelada; modo anterior restaurado.") from original
    return new


def message(text, flags=0):
    import ctypes
    return ctypes.windll.user32.MessageBoxW(None, text, "Church City Kids — Rede", flags)


def network_config(data):
    from church_city_kids.production_network import load_settings
    require_admin(data)
    logs = data / "logs"
    logs.mkdir(exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        logs / "network-config.log", maxBytes=500_000, backupCount=2, encoding="utf-8",
    )
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    current = load_settings(ROOT)
    choice = message(
        f"Modo atual: {current.url}\n\n"
        "Sim: configurar acesso por rede privada (HTTPS).\n"
        "Não: usar somente este computador (modo local).\n"
        "Cancelar: manter como está.", 0x23,
    )
    if choice == 2:
        return
    if choice == 7:
        if current.mode == "local":
            message("O sistema já está no modo local.")
            return
        if message("Voltar ao modo local? Os outros dispositivos serão desconectados.", 0x24) == 6:
            apply_network(data)
            message("Modo local ativo: " + BASE)
        return
    entries = candidates()
    if not entries:
        message(
            "Nenhuma rede privada IPv4 compatível foi encontrada. "
            "Conecte o computador à rede privada da igreja e tente novamente.", 0x30,
        )
        return
    for entry in entries:
        answer = message(
            f"Usar a rede {entry['name']}?\n"
            f"Endereço: https://{entry['address']}:8443/\n"
            f"Rede autorizada: {entry['network']}\n\n"
            "Use apenas uma rede confiável da igreja. "
            "O servidor será reiniciado; faça isso fora do culto.\n"
            "Sim: confirmar; Não: próxima rede; Cancelar: sair.", 0x23,
        )
        if answer == 2:
            return
        if answer == 6:
            settings = apply_network(data, entry)
            public = settings.public_dir(ROOT)
            fingerprint = hashlib.sha256((public / "ChurchCityKids-CA.cer").read_bytes()).hexdigest()
            message(
                "Rede ativa: " + settings.url + "\n\n"
                "Em cada dispositivo autorizado, o administrador deve instalar "
                "o certificado público como raiz confiável, após conferir a impressão SHA-256. "
                "Nunca ignore alertas do navegador.\n\n"
                f"SHA-256: {fingerprint}\n\n"
                "A pasta do certificado será aberta agora."
            )
            os.startfile(str(public))
            return


def elevate_network(data):
    import ctypes
    args = subprocess.list2cmdline([
        "-B", str(Path(__file__).resolve()), "network-config", "--data-dir", str(data)
    ])
    execute = ctypes.windll.shell32.ShellExecuteW
    execute.restype = ctypes.c_ssize_t
    result = execute(
        None, "runas", str(ROOT / "runtime" / "pythonw.exe"), args, str(ROOT), 1
    )
    if result <= 32 and result != 5:
        raise RuntimeError("Não foi possível abrir a configuração de rede.")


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
        "serve-managed", "stop-task", "launch", "network-list",
        "network-enable", "network-disable", "network-config", "network-launch",
    ))
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--autostart", action="store_true")
    parser.add_argument("--address")
    parser.add_argument("--adapter")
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
            from church_city_kids.production_network import load_settings
            if load_settings(ROOT).identity or (ROOT / "network-public").exists():
                lan_call("remove")
        elif args.action == "network-list":
            require_admin(data)
            print(json.dumps(candidates()))
        elif args.action == "network-enable":
            require_admin(data)
            matches = [
                entry for entry in candidates()
                if entry["address"] == args.address and entry["adapter"] == args.adapter
            ]
            if len(matches) != 1:
                raise ValueError("Select an available private adapter and address.")
            apply_network(data, matches[0])
        elif args.action == "network-disable":
            apply_network(data)
        elif args.action == "network-config":
            network_config(data)
        elif args.action == "network-launch":
            elevate_network(data)
        elif args.action == "launch":
            from webbrowser import open as open_browser
            # Even if HTTP is ready, require the registered task to be ours.
            from church_city_kids.production_network import load_settings
            settings = load_settings(ROOT)
            task("start", data)
            wait_healthy(settings=settings)
            if not open_browser(settings.url):
                raise RuntimeError("Cannot open browser.")
    except Exception as exc:
        # Never print exception details from credential handling.
        if args.action == "launch":
            show_error()
        elif args.action in ("network-config", "network-launch"):
            logging.exception("Network configuration failed.")
            message(str(exc), 0x10)
        elif args.action == "bootstrap-stdin":
            print("Administrator could not be created.", file=sys.stderr)
        else:
            logging.error("%s failed: %s", args.action, exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
