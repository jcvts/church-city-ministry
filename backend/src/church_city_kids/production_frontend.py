"""Serve the built frontend without changing the development API app."""

from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

_PUBLIC_PATHS = {
    "/",
    "/index.html",
    "/favicon.svg",
    "/icons.svg",
    "/kids-logo.jpeg",
}


def validate_frontend(directory: Path) -> Path:
    directory = directory.resolve(strict=True)
    if not (directory / "index.html").is_file() or not (directory / "assets").is_dir():
        raise ValueError("Frontend build is incomplete. Run npm run build.")
    if not any((directory / "assets").glob("*.js")):
        raise ValueError("Frontend build has no JavaScript assets.")
    return directory


class ProductionFrontend:
    """Dispatch only frontend GET/HEAD requests to the compiled assets.

    Everything else (including lifespan, API errors and method handling)
    belongs to the existing FastAPI application.
    """

    def __init__(self, api: ASGIApp, directory: Path) -> None:
        self.api = api
        self.static = StaticFiles(directory=validate_frontend(directory), html=True)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in {"GET", "HEAD"}:
            path = scope["path"]
            if path in _PUBLIC_PATHS or path.startswith("/assets/"):
                if "\\" in path or ".." in path.split("/"):
                    response = JSONResponse({"detail": "Not Found"}, status_code=404)
                    await response(scope, receive, send)
                    return
                try:
                    await self.static(scope, receive, send)
                except HTTPException as exc:
                    response = JSONResponse(
                        {"detail": exc.detail},
                        status_code=exc.status_code,
                        headers=exc.headers,
                    )
                    await response(scope, receive, send)
                return
        await self.api(scope, receive, send)
