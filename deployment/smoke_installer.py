"""Disposable Windows CI runner only. Exercise setup, task, login and uninstall."""

from __future__ import annotations

import http.client
import json
import os
import secrets
import shutil
import sqlite3
import ssl
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from smoke_windows import json_request, request

BASE = "http://127.0.0.1:8000"


def run(*command: str, input_data: bytes | None = None, expected: int = 0) -> None:
    result = subprocess.run(command, input=input_data, timeout=420, check=False)
    if result.returncode != expected:
        raise RuntimeError(f"Unexpected exit {result.returncode}; expected {expected}.")


def snapshot(data: Path) -> tuple[bytes, list]:
    with closing(
        sqlite3.connect((data / "church_city_kids.db").as_uri() + "?mode=ro", uri=True)
    ) as conn:
        users = conn.execute(
            "SELECT id, username, password_hash, role, is_active FROM users ORDER BY id"
        ).fetchall()
    return (data / "jwt_secret.key").read_bytes(), users


def smoke(installer: Path, payload: Path) -> None:
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("This smoke must run on a disposable GitHub Windows runner.")
    data = Path(os.environ["ProgramData"]) / "ChurchCityKids"
    app = Path(os.environ["ProgramFiles"]) / "ChurchCityKids"
    if data.exists() or app.exists():
        raise RuntimeError("Refusing to use any existing installation.")
    helper = [
        str(payload / "runtime" / "python.exe"),
        "-B",
        str(payload / "tools" / "windows_runtime.py"),
    ]

    def runtime(
        action: str, *, expected: int = 0, input_data: bytes | None = None
    ) -> None:
        run(
            *helper,
            action,
            "--data-dir",
            str(data),
            expected=expected,
            input_data=input_data,
        )

    runtime("prepare")
    runtime("inspect", expected=10)
    password = "Café-" + secrets.token_urlsafe(24)

    def frame(username: str, secret: str) -> bytes:
        return (
            "\n".join(value.encode("utf-16-le").hex() for value in (username, secret))
            + "\n"
        ).encode("ascii")

    runtime("bootstrap-stdin", input_data=frame("smoke.admin", password))
    runtime("inspect")
    before = snapshot(data)
    runtime(
        "bootstrap-stdin",
        input_data=frame("other.admin", "other-password-123"),
        expected=1,
    )
    assert snapshot(data) == before

    flags = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
    uninstaller = app / "unins000.exe"
    try:
        run(str(installer), *flags)
        assert json_request(BASE, "/health") == {"status": "ok"}
        assert request(BASE, "/")
        result = json_request(
            BASE,
            "/api/auth/login",
            method="POST",
            body={"username": "smoke.admin", "password": password},
        )
        assert result["role"] == "admin"
        assert snapshot(data) == before
        # Task configuration, with no password or data included in output.
        xml = subprocess.check_output(
            [
                str(
                    Path(os.environ["SystemRoot"])
                    / "System32/WindowsPowerShell/v1.0/powershell.exe"
                ),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$ErrorActionPreference = 'Stop'; "
                "[Console]::OutputEncoding = "
                "[System.Text.UTF8Encoding]::new($false); "
                "$service = New-Object -ComObject 'Schedule.Service'; "
                "$service.Connect(); "
                "$service.GetFolder('\\').GetTask('ChurchCityKids-Server').Xml",
            ],
            encoding="utf-8",
        )
        import xml.etree.ElementTree as ET

        root = ET.fromstring(xml.lstrip("\\ufeff").strip())
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        assert root.find(".//t:BootTrigger", ns) is not None
        assert root.findtext(".//t:UserId", namespaces=ns) == "S-1-5-19"
        assert (
            root.findtext(".//t:MultipleInstancesPolicy", namespaces=ns) == "IgnoreNew"
        )
        # Do not change the network category of a real or hosted machine
        # just to make a test pass.
        installed = [
            str(app / "runtime" / "python.exe"),
            "-B",
            str(app / "tools" / "windows_runtime.py"),
        ]

        def network(action, *options, expected=0):
            run(
                *installed, action, "--data-dir", str(data), *options, expected=expected
            )

        network(
            "network-enable",
            "--address",
            "203.0.113.4",
            "--adapter",
            "invalid",
            expected=1,
        )
        available = json.loads(
            subprocess.check_output(
                [*installed, "network-list", "--data-dir", str(data)],
                encoding="utf-8",
                timeout=45,
            )
        )
        if available:
            selected = available[0]
            network(
                "network-enable",
                "--address",
                selected["address"],
                "--adapter",
                selected["adapter"],
            )
            config = json.loads((app / "network-settings.json").read_text())
            assert config["mode"] == "lan"
            public = app / "network-public" / config["identity"]
            context = ssl.create_default_context(
                cafile=str(public / "ChurchCityKids-CA.pem")
            )

            def secure_request(path, body=None):
                connection = http.client.HTTPSConnection(
                    config["address"],
                    8443,
                    context=context,
                    timeout=5,
                )
                try:
                    connection.request(
                        "POST" if body is not None else "GET",
                        path,
                        None if body is None else json.dumps(body),
                        {"Content-Type": "application/json"},
                    )
                    answer = connection.getresponse()
                    assert answer.status == 200
                    return json.loads(answer.read())
                finally:
                    connection.close()

            assert secure_request("/health") == {"status": "ok"}
            assert (
                secure_request(
                    "/api/auth/login",
                    {
                        "username": "smoke.admin",
                        "password": password,
                    },
                )["role"]
                == "admin"
            )
            try:
                request(BASE, "/health")
            except OSError:
                pass
            else:
                raise AssertionError("Local HTTP is still listening in LAN mode.")
            network("network-disable")
            assert json_request(BASE, "/health") == {"status": "ok"}
            assert snapshot(data) == before
            print("PASS: private HTTPS, same database, return to local.")
        else:
            print("SKIP: no private IPv4 adapter; physical LAN acceptance is required.")
            assert json_request(BASE, "/health") == {"status": "ok"}
        # Real installed backup and restore while preserving the accounts.
        # A wrong passphrase and a missing confirmation must not stop the server
        # or alter the live database/security key.
        export = payload.parent / "smoke-protected.cckb"
        backup_password = "Backup-" + secrets.token_urlsafe(24)

        def passframe(value):
            return (value.encode("utf-16-le").hex() + "\n").encode("ascii")

        def backup(action, *options, secret=None, expected=0):
            run(
                *installed,
                action,
                "--data-dir",
                str(data),
                *options,
                expected=expected,
                input_data=None if secret is None else passframe(secret),
            )

        token = json_request(
            BASE,
            "/api/auth/login",
            method="POST",
            body={"username": "smoke.admin", "password": password},
        )["access_token"]
        initial_settings = json_request(BASE, "/api/admin/settings", token=token)
        backup("backup-create")
        assert list((data / "backups" / "manual").glob("*.db"))
        backup("backup-export", "--backup-file", str(export), secret=backup_password)
        assert export.is_file()
        assert not export.read_bytes().startswith(b"SQLite format 3")
        backup(
            "backup-restore",
            "--backup-file",
            str(export),
            secret=backup_password,
            expected=1,
        )
        backup(
            "backup-restore",
            "--backup-file",
            str(export),
            "--confirmed",
            secret="wrong-passphrase-123",
            expected=1,
        )
        assert snapshot(data) == before
        assert json_request(BASE, "/health") == {"status": "ok"}
        changed_settings = {"pager_required": not initial_settings["pager_required"]}
        assert (
            json_request(
                BASE,
                "/api/admin/settings",
                method="PATCH",
                token=token,
                body=changed_settings,
            )
            == changed_settings
        )
        backup(
            "backup-restore",
            "--backup-file",
            str(export),
            "--confirmed",
            secret=backup_password,
        )
        assert json_request(BASE, "/health") == {"status": "ok"}
        assert snapshot(data)[1] == before[1]
        assert snapshot(data)[0] != before[0]
        assert list((data / "backups" / "safety").glob("*.db"))
        request(BASE, "/api/admin/settings", token=token, expected=401)
        fresh_token = json_request(
            BASE,
            "/api/auth/login",
            method="POST",
            body={"username": "smoke.admin", "password": password},
        )["access_token"]
        assert (
            json_request(BASE, "/api/admin/settings", token=fresh_token)
            == initial_settings
        )
        before = snapshot(data)
        print(
            "PASS: encrypted backup, refusal, confirmed restore, session invalidation."
        )
        # Exercise the real update transaction using a simulated prior build
        # identity. The actual schema migration is tested independently with an
        # additional revision by test_production_upgrade.py.
        build_path = app / "build.json"
        new_build = json.loads((payload / "build.json").read_text(encoding="utf-8"))
        legacy_build = {**new_build, "commit": "a" * 40}
        legacy_build.pop("deployment_version", None)
        build_path.write_text(json.dumps(legacy_build), encoding="utf-8")
        obsolete = app / "app" / "legacy-only.txt"
        obsolete.write_text("Old release only", encoding="utf-8")
        journal = app.parent / "ChurchCityKids-upgrade"

        def network_identity():
            files = [app / "network-settings.json"]
            for directory in (app / "network-public", data / "tls"):
                if directory.exists():
                    files.extend(item for item in directory.rglob("*") if item.is_file())
            return {str(path): path.read_bytes() for path in files if path.is_file()}

        identity_before = network_identity()
        # Real rollback including file replacement, task stop/start and ACLs.
        # This extracted payload has a broken frontend so readiness must fail.
        broken = payload.parent / "broken-upgrade"
        shutil.copytree(payload, broken)
        for asset in (broken / "frontend" / "assets").glob("*.js"):
            asset.unlink()
        run(
            str(broken / "runtime" / "python.exe"),
            "-B",
            str(broken / "tools" / "windows_upgrade.py"),
            "--app-dir", str(app),
            "--data-dir", str(data),
            expected=1,
        )
        assert json.loads(build_path.read_text(encoding="utf-8")) == legacy_build
        assert obsolete.is_file()
        assert not (journal / "pending.json").exists()
        assert json.loads((journal / "completed.json").read_text())["result"] == "rolled-back"
        assert snapshot(data) == before
        assert network_identity() == identity_before
        assert json_request(BASE, "/health") == {"status": "ok"}
        assert json_request(BASE, "/api/admin/settings", token=fresh_token) == initial_settings
        print("PASS: real failed update rolls back and preserves data and credentials.")

        # The second setup EXE must update without requesting new credentials.
        setup_log = payload.parent / 'upgrade-setup.log'
        try:
            run(str(installer), *flags, f'/LOG={setup_log}')
        except Exception:
            if setup_log.is_file():
                print(setup_log.read_text(encoding='utf-8-sig', errors='replace')[-20000:])
            raise
        assert json.loads(build_path.read_text(encoding="utf-8")) == new_build
        assert not obsolete.exists()
        assert (journal / "previous" / "app" / "legacy-only.txt").is_file()
        assert not (journal / "pending.json").exists()
        assert json.loads((journal / "completed.json").read_text())["result"] == "updated"
        assert len(list(data.glob("backups/upgrade/*/previous.db"))) >= 2
        assert snapshot(data) == before
        assert network_identity() == identity_before
        assert json_request(BASE, "/health") == {"status": "ok"}
        assert request(BASE, "/")
        assert json_request(BASE, "/api/admin/settings", token=fresh_token) == initial_settings
        print("PASS: actual installer update, previous runtime, checkpoint, data and login.")
    except Exception:
        # This is a disposable CI database; include the synthetic diagnostics
        # for the next iteration, without exposing any production data.
        log = data / "logs" / "upgrade.log"
        if log.is_file():
            print(log.read_text(encoding="utf-8", errors="replace")[-12000:])
        raise
    finally:
        if uninstaller.is_file() and not (
            app.parent / "ChurchCityKids-upgrade" / "pending.json"
        ).exists():
            run(str(uninstaller), *flags)
    for _ in range(60):
        if not app.exists():
            break
        time.sleep(0.5)
    assert not app.exists(), "Installed files remained after uninstall."
    assert snapshot(data) == before, "Uninstall altered persistent credentials."
    assert not (app.parent / "ChurchCityKids-upgrade").exists()
    assert list(data.glob("backups/upgrade/*/previous.db")), "Upgrade backups were removed."
    assert (
        subprocess.run(
            ["schtasks.exe", "/query", "/tn", "ChurchCityKids-Server"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        != 0
    )
    print(
        "PASS: stdin bootstrap, actual installer, managed server, login, preservation, uninstall."
    )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: smoke_installer.py <setup exe> <extracted payload>")
    smoke(Path(sys.argv[1]), Path(sys.argv[2]))
