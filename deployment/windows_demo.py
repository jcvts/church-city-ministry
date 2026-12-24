"""Per-user demonstration on loopback, with no task or firewall rule."""

from __future__ import annotations

import argparse
import ctypes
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
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
INI = ROOT / "app" / "alembic.ini"
FRONTEND = ROOT / "frontend"
PORT = 8765
URL = f"http://127.0.0.1:{PORT}/"
RUNNING_MUTEX = r"Global\ChurchCityKidsDemoRunning"
INSTALLING_MUTEX = r"Global\ChurchCityKidsDemoInstalling"


class BusyError(RuntimeError):
    pass


def message(text, flags=0):
    return ctypes.windll.user32.MessageBoxW(
        None, text, "Church City Kids — Demonstração", flags
    )


def installer_active(kernel):
    from ctypes import wintypes

    kernel.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.OpenMutexW.restype = wintypes.HANDLE
    handle = kernel.OpenMutexW(0x00100000, False, INSTALLING_MUTEX)
    if handle:
        kernel.CloseHandle(handle)
        return True
    # Access denied to a named object is treated as present, not absent.
    error = ctypes.get_last_error()
    return error != 2


@contextmanager
def running_marker():
    """Signal all demo operations to Setup, including other Windows users."""
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", ctypes.c_void_p),
            ("bInheritHandle", wintypes.BOOL),
        ]

    descriptor = ctypes.c_void_p()
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
    ]
    convert.restype = wintypes.BOOL
    # This public mutex contains no data. Setup and other users need to see it.
    if not convert(
        "D:(A;;GA;;;AU)(A;;GA;;;SY)(A;;GA;;;BA)",
        1, ctypes.byref(descriptor), None,
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    security = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
    kernel.CreateMutexW.argtypes = [
        ctypes.POINTER(SecurityAttributes), wintypes.BOOL, wintypes.LPCWSTR,
    ]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    try:
        handle = kernel.CreateMutexW(ctypes.byref(security), False, RUNNING_MUTEX)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.LocalFree(descriptor)
    try:
        # Publish our marker before checking Setup's marker to close the race.
        if installer_active(kernel):
            raise BusyError("Aguarde o término da instalação da demonstração.")
        yield
    finally:
        kernel.CloseHandle(handle)


def data_path():
    from church_city_kids.demo_environment import require_demo_directory

    # Always the current, non-elevated user's profile. No data path argument.
    data = Path(os.environ["LOCALAPPDATA"]).absolute() / "ChurchCityKids" / "Demo"
    require_demo_directory(data)
    return data


def control_path(data, name):
    path = data.parent / (".demo-" + name)
    if path.is_symlink() or path != path.resolve():
        raise ValueError("Unexpected demonstration control path.")
    return path


@contextmanager
def exclusive(path):
    import msvcrt

    with path.open("a+b") as file:
        # Windows permits locking a byte beyond EOF; unlike writing a sentinel,
        # this does not modify another process's locked byte.
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise BusyError("Demonstração em uso. Aguarde e tente novamente.") from exc
        try:
            yield
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


def instance_id(data):
    from church_city_kids.demo_environment import INSTANCE_FILE

    marker = data / INSTANCE_FILE
    if marker.is_symlink():
        raise ValueError("Invalid demonstration identity.")
    return UUID(hex=marker.read_text(encoding="ascii").strip()).hex


def healthy(data):
    try:
        marker = instance_id(data)
    except (OSError, ValueError):
        return False
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=1)
    try:
        conn.request("GET", "/health")
        response = conn.getresponse()
        return (
            response.status == 200
            and response.getheader("X-ChurchCityKids-Demo") == marker
            and json.loads(response.read(4096)) == {"status": "ok"}
        )
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def port_free():
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", PORT))


def show_credentials(credentials):
    from church_city_kids.demo_environment import ADMIN_USERNAME, VOLUNTEER_USERNAME

    if credentials is None:
        return
    message(
        "Estes são os acessos iniciais EXCLUSIVOS da demonstração. "
        "Não os use na produção.\n\n"
        f"Administrador\nUsuário: {ADMIN_USERNAME}\n"
        f"Senha: {credentials.admin_password}\n\n"
        f"Recepção\nUsuário: {VOLUNTEER_USERNAME}\n"
        f"Senha: {credentials.volunteer_password}\n\n"
        "Use somente dados fictícios. O atalho de reinicialização "
        "recria os dados e restaura a senha inicial da demonstração.",
        0x40,
    )


def stop(data):
    server_lock = control_path(data, "server.lock")
    signal = control_path(data, "stop.request")
    try:
        with exclusive(server_lock):
            signal.unlink(missing_ok=True)
            return
    except BusyError:
        pass
    signal.write_text("stop", encoding="ascii")
    deadline = time.monotonic() + 50
    while time.monotonic() < deadline:
        try:
            with exclusive(server_lock):
                signal.unlink(missing_ok=True)
                return
        except BusyError:
            time.sleep(0.25)
    raise BusyError("A demonstração não encerrou. Não altere os dados; tente novamente.")


def serve(data):
    import uvicorn
    from church_city_kids.demo_environment import validate_demo
    from church_city_kids.production_frontend import ProductionFrontend

    with exclusive(control_path(data, "server.lock")):
        signal = control_path(data, "stop.request")
        if signal.exists():
            raise BusyError("Encerramento pendente.")
        validate_demo(data, INI)
        identity = instance_id(data)
        logs = data / "logs"
        logs.mkdir(exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            logs / "demo-server.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        logging.basicConfig(level=logging.INFO, handlers=[handler])
        from church_city_kids.api.main import app

        server = uvicorn.Server(uvicorn.Config(
            ProductionFrontend(app, FRONTEND),
            host="127.0.0.1", port=PORT, workers=1, reload=False,
            proxy_headers=False, lifespan="on", access_log=False, log_config=None,
            headers=[("X-ChurchCityKids-Demo", identity)],
            timeout_graceful_shutdown=25,
        ))
        done = threading.Event()

        def watch():
            while not done.wait(0.25):
                if signal.exists():
                    server.should_exit = True
                    return

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            server.run()
            if not server.started:
                raise RuntimeError("Servidor de demonstração não iniciou.")
        finally:
            done.set()
            watcher.join(timeout=2)


def launch(data):
    from webbrowser import open as open_browser

    from church_city_kids.demo_environment import prepare_demo

    if not healthy(data):
        with exclusive(control_path(data, "server.lock")):
            port_free()
            control_path(data, "stop.request").unlink(missing_ok=True)
            credentials = prepare_demo(data, INI)
            instance_id(data)
            show_credentials(credentials)
        subprocess.Popen(
            [str(ROOT / "runtime" / "pythonw.exe"), "-B", str(Path(__file__).resolve()), "serve"],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
            close_fds=True,
        )
        deadline = time.monotonic() + 60
        while not healthy(data):
            if time.monotonic() >= deadline:
                raise RuntimeError("Servidor de demonstração não respondeu.")
            time.sleep(0.4)
    if not open_browser(URL):
        raise RuntimeError(f"Abra {URL} no navegador.")


def reset(data):
    from church_city_kids.demo_environment import prepare_demo

    if message(
        "Recriar todos os dados FICTÍCIOS da demonstração?\n\n"
        "Os dados da demonstração atual serão arquivados e a senha inicial "
        "será restaurada. A instalação real não será alterada.",
        0x24 | 0x100,  # Yes/No, default No
    ) != 6:
        return
    stop(data)
    with exclusive(control_path(data, "server.lock")):
        credentials = prepare_demo(data, INI, reset=True)
        show_credentials(credentials)
    launch(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("launch", "serve", "stop", "reset"))
    args = parser.parse_args()
    if sys.platform != "win32":
        raise RuntimeError("Windows demonstration runtime required.")
    try:
        with running_marker():
            data = data_path()
            data.parent.mkdir(parents=True, exist_ok=True)
            if args.action == "serve":
                serve(data)
            else:
                with exclusive(control_path(data, "control.lock")):
                    if args.action == "launch":
                        launch(data)
                    elif args.action == "stop":
                        stop(data)
                        message("Demonstração encerrada.", 0x40)
                    else:
                        reset(data)
    except Exception as exc:
        # No credential values are included in exceptions or logs by this tool.
        logging.exception("Demonstration operation failed.")
        if args.action != "serve":
            message(
                "Não foi possível concluir a operação.\n\n"
                + str(exc)
                + "\n\nA instalação real não foi alterada.",
                0x10,
            )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
