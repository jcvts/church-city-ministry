"""Compile the already validated staging ZIP; never download tools on target PCs."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from build_windows import RELEASE_VERSION

ROOT = Path(__file__).resolve().parent
VERSION = "7.1.1"
URL = "https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe"
SHA256 = "8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0"
INSTALLER = f"ChurchCityKids-Setup-{RELEASE_VERSION}.exe"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(output: Path) -> None:
    if sys.platform != "win32":
        raise RuntimeError("Build the installer on Windows.")
    staging = output / "ChurchCityKids-Windows-x64.zip"
    if (output / INSTALLER).exists():
        raise RuntimeError("Installer already exists; preserve it before rebuilding.")
    with tempfile.TemporaryDirectory(prefix="cck-inno-") as folder:
        scratch = Path(folder)
        download = scratch / "inno.exe"
        with urllib.request.urlopen(URL, timeout=120) as response, download.open("xb") as file:
            shutil.copyfileobj(response, file)
        if digest(download) != SHA256:
            raise RuntimeError("Inno Setup checksum mismatch.")
        compiler = scratch / "compiler"
        subprocess.run(
            [str(download), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
             "/SP-", f"/DIR={compiler}"],
            check=True, timeout=180,
        )
        payload = scratch / "payload"
        with zipfile.ZipFile(staging) as archive:
            archive.extractall(payload)
        for file in ("runtime/pythonw.exe", "tools/windows_runtime.py", "tools/windows_task.ps1", "tools/windows_upgrade.py"):
            if not (payload / file).is_file():
                raise RuntimeError(f"Missing installer payload: {file}")
        subprocess.run(
            [str(compiler / "ISCC.exe"), f"/DPayload={payload}", f"/DUpgradeArchive={staging}",
             f"/DReleaseVersion={RELEASE_VERSION}", f"/O{scratch}",
             str(ROOT / "installer.iss")], check=True, timeout=600,
        )
        # Smoke the actual EXE before publishing it.
        subprocess.run(
            [sys.executable, str(ROOT / "smoke_installer.py"),
             str(scratch / INSTALLER), str(payload)],
            check=True, timeout=1000,
        )
        shutil.copy2(scratch / INSTALLER, output / INSTALLER)
    (output / "installer-build.json").write_text(json.dumps({
        "version": RELEASE_VERSION, "compiler": VERSION, "compiler_sha256": SHA256,
        "staging_sha256": digest(staging), "installer_sha256": digest(output / INSTALLER),
        "distribution": "unsigned-internal-test",
    }, indent=2) + "\n", encoding="utf-8")
    (output / "SHA256SUMS.txt").write_text("".join(
        f"{digest(file)}  {file.name}\n" for file in sorted(output.iterdir())
        if file.is_file() and file.name != "SHA256SUMS.txt"
    ), encoding="ascii")
    print(f"Installer validated: {output / INSTALLER}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: build_installer.py <staging output directory>")
    build(Path(sys.argv[1]).resolve(strict=True))
