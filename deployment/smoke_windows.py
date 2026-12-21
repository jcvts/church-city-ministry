"""Exercise the built package with disposable data and its private interpreter."""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(
    base: str,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    token: str | None = None,
    expected: int = 200,
) -> bytes:
    headers = {}
    payload = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(body).encode("utf-8")
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=payload, headers=headers, method=method)
    try:
        with OPENER.open(req, timeout=10) as response:
            if response.status != expected:
                raise RuntimeError(f"{method} {path}: unexpected HTTP {response.status}")
            return response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == expected:
            return exc.read()
        # Do not dump headers, authentication tokens or request bodies.
        raise RuntimeError(f"{method} {path}: HTTP {exc.code}, expected {expected}") from exc


def json_request(base: str, path: str, **kwargs: Any) -> Any:
    return json.loads(request(base, path, **kwargs))


def private_environment(bundle: Path) -> dict[str, str]:
    env = dict(os.environ)
    # Make accidental use of a global Python installation or dev database fail.
    for name in list(env):
        if name.upper().startswith("PYTHON") or name.upper() in {
            "VIRTUAL_ENV", "CHURCH_CITY_KIDS_DB_PATH", "CHURCH_CITY_JWT_SECRET_KEY",
        }:
            env.pop(name, None)
    system_root = Path(env.get("SYSTEMROOT", env.get("SystemRoot", r"C:\Windows")))
    env["PATH"] = os.pathsep.join(
        [str(bundle / "runtime"), str(system_root / "System32"), str(system_root)]
    )
    return env


@contextmanager
def server(
    command: list[str], cwd: Path, env: dict[str, str], port: int
) -> Iterator[str]:
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile(mode="w+b") as log:
        proc = subprocess.Popen(
            command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )
        failed = True
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError(f"Server exited early: {proc.returncode}")
                try:
                    if json_request(base, "/health") == {"status": "ok"}:
                        break
                except (OSError, RuntimeError):
                    time.sleep(0.25)
            else:
                raise RuntimeError("Server did not become healthy.")
            yield base
            failed = False
        finally:
            if proc.poll() is None:
                # Best effort graceful shutdown for a technical smoke only.
                # Service supervision and guaranteed graceful stop belong to P-U03.
                try:
                    proc.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
                    proc.wait(timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
            if failed:
                log.seek(0)
                # All data in this test is synthetic and disposable.
                print(log.read().decode("utf-8", errors="replace"), file=sys.stderr)


def smoke(bundle: Path) -> None:
    bundle = bundle.resolve(strict=True)
    private_python = bundle / "runtime" / "python.exe"
    environment = private_environment(bundle)
    with tempfile.TemporaryDirectory(prefix="CCK smoke ") as temporary:
        outside = Path(temporary)
        data = outside / "Dados de teste São José"
        common = [
            str(private_python), "-B", "-m", "church_city_kids.production",
        ]
        options = [
            "--data-dir", str(data),
            "--alembic-config", str(bundle / "app" / "alembic.ini"),
            "--frontend-dir", str(bundle / "frontend"),
        ]

        def cli(action: str, *, expected_success: bool = True) -> None:
            result = subprocess.run(
                common + [action] + options, cwd=outside, env=environment,
                timeout=40, check=False, capture_output=True, text=True, encoding="utf-8",
                errors="replace",
            )
            if (result.returncode == 0) != expected_success:
                raise RuntimeError(
                    f"{action}: unexpected exit {result.returncode}\n"
                    + result.stdout + result.stderr
                )

        # Confirm that missing initialization is rejected without writing data.
        cli("check", expected_success=False)
        if data.exists():
            raise RuntimeError("Readiness check created data unexpectedly.")
        cli("prepare")
        secret = (data / "jwt_secret.key").read_bytes()
        cli("prepare")
        if (data / "jwt_secret.key").read_bytes() != secret:
            raise RuntimeError("Preparation replaced the persistent key.")
        cli("check", expected_success=False)

        # Real native imports and first-admin bootstrap, via a secure test-only
        # stdin channel. There is no password command-line argument or default
        # password in the package.
        password = secrets.token_urlsafe(24)
        test_bootstrap = (
            "import io,json,sys, pathlib\n"
            "import alembic,argon2,cffi,fastapi,httptools,jwt,phonenumbers,"
            "pydantic_core,sqlalchemy,uvicorn,watchfiles,websockets,yaml\n"
            "from PIL import Image\n"
            "from church_city_kids.production import bootstrap_initial_admin\n"
            "root=pathlib.Path(sys.argv[1]).resolve()\n"
            "assert all(pathlib.Path(p).resolve().is_relative_to(root) for p in sys.path if p)\n"
            "assert sys.flags.isolated and sys.flags.safe_path\n"
            "payload=json.load(sys.stdin)\n"
            "d=pathlib.Path(sys.argv[2]); a=root/'app'/'alembic.ini'\n"
            "assert bootstrap_initial_admin(d,a,'smoke.admin',payload['password'])\n"
            "assert not bootstrap_initial_admin(d,a,'new.admin',payload['password'])\n"
            "s=io.BytesIO(); Image.new('RGB',(16,16),'blue').save(s,format='PNG')\n"
            "print(__import__('base64').b64encode(s.getvalue()).decode('ascii'))\n"
        )
        bootstrap = subprocess.run(
            [str(private_python), "-B", "-c", test_bootstrap, str(bundle), str(data)],
            input=json.dumps({"password": password}), text=True, encoding="utf-8",
            capture_output=True, cwd=outside, env=environment, check=True, timeout=60,
        )
        photo_b64 = bootstrap.stdout.strip().splitlines()[-1]
        base64.b64decode(photo_b64, validate=True)
        cli("check")

        with socket.socket() as free_socket:
            free_socket.bind(("127.0.0.1", 0))
            port = free_socket.getsockname()[1]
        command = common + ["serve"] + options + ["--port", str(port)]
        with server(command, outside, environment, port) as base:
            html = request(base, "/").decode("utf-8")
            assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
            if not any(asset.endswith(".js") for asset in assets):
                raise RuntimeError("The homepage does not reference compiled JavaScript.")
            for asset in assets:
                if not request(base, asset):
                    raise RuntimeError(f"Empty compiled asset: {asset}")
            request(base, "/kids-logo.jpeg")
            request(base, "/assets/__missing__.js", expected=404)
            request(base, "/api/__missing__", expected=404)
            request(base, "/health", method="POST", expected=405)
            request(base, "/api/rooms", expected=401)
            login = json_request(
                base, "/api/auth/login", method="POST",
                body={"username": "smoke.admin", "password": password},
            )
            if login["role"] != "admin":
                raise RuntimeError("Incorrect role after initial login.")
            token = login["access_token"]
            json_request(
                base, "/api/admin/settings", method="PATCH", token=token,
                body={"pager_required": False},
            )
            room = json_request(
                base, "/api/rooms", method="POST", token=token, expected=201,
                body={"name": "Sala Ficticia", "min_age_years": 0, "max_age_years": 12},
            )
            now = datetime.now().replace(microsecond=0)
            service = json_request(
                base, "/api/services", method="POST", token=token, expected=201,
                body={
                    "name": "Culto Ficticio", "starts_at": now.isoformat(),
                    "ends_at": (now + timedelta(hours=1)).isoformat(),
                },
            )
            service_id = service["service_id"]
            sessions = json_request(base, f"/api/sessions?service_id={service_id}", token=token)
            session = next(item for item in sessions if item["room_id"] == room["room_id"])
            json_request(base, f"/api/sessions/{session['session_id']}/open", method="POST", token=token)
            family = json_request(
                base, "/api/children", method="POST", token=token, expected=201,
                body={
                    "child_name": "Crianca Ficticia",
                    "birth_date": date(now.year - 5, 1, 1).isoformat(),
                    "guardian_name": "Responsavel Ficticio",
                    "relationship": "mae",
                    "photo": {"image_base64": photo_b64, "consent_confirmed": True},
                },
            )
            child_id, guardian_id = family["child_id"], family["guardian_id"]
            if not request(base, f"/api/children/{child_id}/photo", token=token):
                raise RuntimeError("Photo was not stored.")
            attendance = json_request(
                base, "/api/check-ins", method="POST", token=token, expected=201,
                body={
                    "child_id": child_id, "session_id": session["session_id"],
                    "occurred_at": now.isoformat(), "pager_id": None,
                },
            )
            attendance_id = attendance["attendance_id"]
            json_request(
                base, "/api/check-outs", method="POST", token=token,
                body={
                    "attendance_id": attendance_id, "guardian_id": guardian_id,
                    "occurred_at": (now + timedelta(seconds=1)).isoformat(),
                },
            )
        # A second launch must retain the same users, data, history, JWT key.
        cli("prepare")
        if (data / "jwt_secret.key").read_bytes() != secret:
            raise RuntimeError("JWT key changed after running the application.")
        with server(command, outside, environment, port) as base:
            # Old token still works, proving the persistent signing key is used.
            json_request(base, f"/api/children/{child_id}", token=token)
            history = json_request(base, f"/api/children/{child_id}/attendance", token=token)
            if not any(
                item["attendance_id"] == attendance_id and item["checked_out_at"]
                for item in history
            ):
                raise RuntimeError("Checkout history was not persisted.")
        print("PASS: private runtime, frontend/API, migrations, login, photo, attendance, persistence.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: smoke_windows.py <bundle directory>")
    smoke(Path(sys.argv[1]))
