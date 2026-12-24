"""Build the offline Windows x64 staging package from a clean Git commit.

Run on Windows with the exact full CPython version, uv, Node.js and Git.
The target machine never runs pip, npm, uv or Git.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import urllib.request
import zipfile
from pathlib import Path

RELEASE_VERSION = "0.1.2"
PYTHON_VERSION = "3.14.11"
PYTHON_EMBED_URL = (
    "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
)
# Published at https://www.python.org/downloads/release/python-31411/
PYTHON_EMBED_SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
UV_VERSION = "0.13.15"
NODE_VERSION = "v24.24.0"
ROOT = Path(__file__).resolve().parent.parent


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tool(name: str) -> str:
    result = shutil.which(name)
    if not result:
        raise RuntimeError(f"Required build tool not found: {name}")
    return result


def run(*args: str, cwd: Path, timeout: int = 1200) -> None:
    subprocess.run(args, cwd=cwd, check=True, timeout=timeout)


def capture(*args: str, cwd: Path) -> str:
    return subprocess.check_output(
        args, cwd=cwd, text=True, encoding="utf-8", timeout=60
    ).strip()


def verify_builder() -> dict[str, str]:
    if (
        sys.platform != "win32"
        or platform.machine().upper() != "AMD64"
        or sys.maxsize <= 2**32
        or platform.python_implementation() != "CPython"
        or platform.python_version() != PYTHON_VERSION
        or sysconfig.get_config_var("Py_GIL_DISABLED")
    ):
        raise RuntimeError(f"Use standard Windows x64 CPython {PYTHON_VERSION}.")
    uv_version = capture(tool("uv"), "--version", cwd=ROOT)
    node_version = capture(tool("node"), "--version", cwd=ROOT)
    npm_version = capture(tool("npm.cmd"), "--version", cwd=ROOT)
    if uv_version.split()[1] != UV_VERSION or node_version != NODE_VERSION:
        raise RuntimeError(f"Use uv {UV_VERSION} and Node.js {NODE_VERSION}.")
    if capture(tool("git"), "status", "--porcelain", "--untracked-files=no", cwd=ROOT):
        raise RuntimeError("Commit tracked changes before creating a package.")
    run(
        tool("git"),
        "ls-files",
        "--error-unmatch",
        "deployment/build_windows.py",
        cwd=ROOT,
    )
    return {
        "python": platform.python_version(),
        "uv": uv_version,
        "node": node_version,
        "npm": npm_version,
        "architecture": "win_amd64",
        "commit": capture(tool("git"), "rev-parse", "HEAD", cwd=ROOT),
    }


def download_runtime(destination: Path) -> None:
    print("Downloading and verifying private CPython runtime...", flush=True)
    with urllib.request.urlopen(PYTHON_EMBED_URL, timeout=120) as response:
        with destination.open("xb") as stream:
            shutil.copyfileobj(response, stream)
    if digest(destination) != PYTHON_EMBED_SHA256:
        raise RuntimeError("CPython archive SHA-256 does not match python.org.")


def copy_frontend_licenses(frontend: Path, destination: Path) -> None:
    """Keep license notices for runtime npm dependencies (not build tools)."""
    lock = json.loads((frontend / "package-lock.json").read_text(encoding="utf-8"))
    destination.mkdir(parents=True)
    for package_path, meta in lock["packages"].items():
        if not package_path or meta.get("dev"):
            continue
        package_dir = frontend / package_path
        matches = sorted(
            p
            for p in package_dir.iterdir()
            if p.is_file()
            and p.name.upper().startswith(("LICENSE", "COPYING", "NOTICE"))
        )
        if not matches:
            raise RuntimeError(f"No runtime license notice for {package_path}.")
        # Preserve nested package names without path traversal.
        name = package_path.replace("/", "__").replace("@", "_")
        target = destination / f"{name}-{meta['version']}"
        target.mkdir()
        for notice in matches:
            shutil.copy2(notice, target / notice.name)


def build() -> Path:
    metadata = verify_builder()
    commit = metadata["commit"]
    output = ROOT / "deployment" / "dist" / commit[:12]
    if output.exists():
        raise RuntimeError(
            f"Output already exists: {output}. Preserve or move it first."
        )

    with tempfile.TemporaryDirectory(prefix="cck-build-") as folder:
        temporary = Path(folder)
        source_zip = temporary / "ChurchCityKids-source.zip"
        # The package and matching source archive include tracked files only.
        run(
            tool("git"),
            "archive",
            "--format=zip",
            f"--output={source_zip}",
            "HEAD",
            cwd=ROOT,
        )
        source = temporary / "source"
        with zipfile.ZipFile(source_zip) as archive:
            archive.extractall(source)
        backend, frontend = source / "backend", source / "frontend"
        bundle = temporary / "ChurchCityKids"
        runtime = bundle / "runtime"
        runtime.mkdir(parents=True)
        app = bundle / "app"
        app.mkdir()
        licenses = bundle / "licenses"
        licenses.mkdir()

        embedded_zip = temporary / "python-embed.zip"
        download_runtime(embedded_zip)
        with zipfile.ZipFile(embedded_zip) as archive:
            archive.extractall(runtime)
        private_python = runtime / "python.exe"
        if not private_python.is_file() or not (runtime / "python314._pth").is_file():
            raise RuntimeError("Expected CPython embedded runtime files are missing.")
        # The isolated runtime always finds its own application and vendored
        # wheel packages, not the current directory or global Python packages.
        (runtime / "python314._pth").write_text(
            "python314.zip\n.\nLib\\site-packages\n..\\app\\src\nimport site\n",
            encoding="ascii",
        )
        site_packages = runtime / "Lib" / "site-packages"
        site_packages.mkdir(parents=True)
        requirements = temporary / "requirements-runtime.txt"
        print("Exporting locked production requirements...", flush=True)
        run(
            tool("uv"),
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--format",
            "requirements.txt",
            "--output-file",
            str(requirements),
            cwd=backend,
        )
        run(
            sys.executable,
            "-m",
            "pip",
            "--isolated",
            "install",
            "--disable-pip-version-check",
            "--require-hashes",
            "--only-binary=:all:",
            "--index-url",
            "https://pypi.org/simple",
            "--no-compile",
            "--target",
            str(site_packages),
            "-r",
            str(requirements),
            cwd=backend,
        )
        # Retain .dist-info and license files. Console launchers generated by
        # the build interpreter point at that interpreter, so do not ship them.
        shutil.rmtree(site_packages / "Scripts", ignore_errors=True)
        shutil.copy2(requirements, licenses / "requirements-runtime.txt")
        shutil.copy2(source / "LICENSE", licenses / "ChurchCityKids-LICENSE.txt")
        shutil.copy2(runtime / "LICENSE.txt", licenses / "Python-LICENSE.txt")

        shutil.copytree(
            backend / "src" / "church_city_kids", app / "src" / "church_city_kids"
        )
        shutil.copytree(backend / "migrations", app / "migrations")
        shutil.copy2(backend / "alembic.ini", app / "alembic.ini")
        print("Building the frontend from package-lock.json...", flush=True)
        run(
            tool("npm.cmd"),
            "ci",
            "--include=dev",
            "--no-audit",
            "--no-fund",
            cwd=frontend,
        )
        run(tool("npm.cmd"), "run", "build", cwd=frontend)
        shutil.copytree(frontend / "dist", bundle / "frontend")
        copy_frontend_licenses(frontend, licenses / "frontend")

        (bundle / "tools").mkdir()
        for filename in (
            "local.cmd",
            "windows_runtime.py",
            "windows_task.ps1",
            "windows_lan.ps1",
            "windows_backup.ps1",
            "windows_upgrade.py",
            "windows_demo.py",
        ):
            shutil.copy2(source / "deployment" / filename, bundle / "tools" / filename)
        shutil.copy2(source / "deployment" / "README.md", bundle / "README.md")
        shutil.copy2(source / "deployment" / "INSTALLER.md", bundle / "INSTALLER.md")
        metadata.update(
            {
                "release_kind": "internal-test-staging",
                "deployment_version": RELEASE_VERSION,
                "python_embed_sha256": PYTHON_EMBED_SHA256,
                "backend_lock_sha256": digest(backend / "uv.lock"),
                "frontend_lock_sha256": digest(frontend / "package-lock.json"),
                "runtime_requirements_sha256": digest(requirements),
                "source_archive_sha256": digest(source_zip),
            }
        )
        (bundle / "build.json").write_text(
            json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
        )

        print(
            "Testing TLS identity and LAN boundary in the private runtime...",
            flush=True,
        )
        run(
            str(private_python),
            "-B",
            str(backend / "tests" / "test_production_network.py"),
            cwd=temporary,
            timeout=60,
        )
        print("Testing protected database backup in the private runtime...", flush=True)
        run(
            str(private_python),
            "-B",
            str(backend / "tests" / "test_production_backup.py"),
            cwd=temporary,
            timeout=120,
        )
        print("Testing offline upgrade transactions in private runtime...", flush=True)
        run(
            str(private_python), "-B",
            str(source / "deployment" / "test_windows_upgrade.py"),
            cwd=temporary, timeout=180,
        )
        print("Testing staged database migrations in private runtime...", flush=True)
        run(
            str(private_python), "-B",
            str(backend / "tests" / "test_production_upgrade.py"),
            cwd=temporary, timeout=180,
        )
        print("Testing isolated demonstration data in private runtime...", flush=True)
        run(
            str(private_python), "-B",
            str(backend / "tests" / "test_demo_environment.py"),
            cwd=temporary, timeout=180,
        )
        print("Testing the isolated staging package...", flush=True)
        run(
            sys.executable,
            str(source / "deployment" / "smoke_windows.py"),
            str(bundle),
            cwd=temporary,
            timeout=240,
        )
        # Publish artifacts only after the staging smoke passed.
        result = temporary / "result"
        result.mkdir()
        package_zip = Path(
            shutil.make_archive(
                str(result / "ChurchCityKids-Windows-x64"), "zip", bundle
            )
        )
        shutil.copy2(source_zip, result / source_zip.name)
        shutil.copy2(bundle / "build.json", result / "build.json")
        (result / "SHA256SUMS.txt").write_text(
            "".join(
                f"{digest(result / name)}  {name}\n"
                for name in [package_zip.name, source_zip.name, "build.json"]
            ),
            encoding="ascii",
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(result, output)
        print(f"Staging artifacts: {output}", flush=True)
    return output


if __name__ == "__main__":
    try:
        build()
    except Exception as exc:
        print(f"Build failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
