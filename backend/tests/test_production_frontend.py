"""Production asset dispatch must not change the development API."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi import FastAPI
from fastapi.testclient import TestClient

from church_city_kids.production_frontend import (
    ProductionFrontend,
    validate_frontend,
)


class ProductionFrontendTests(TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        (self.directory / "assets").mkdir()
        (self.directory / "assets" / "app.js").write_text("console.log(1)")
        (self.directory / "index.html").write_text("<html>Production frontend</html>")
        (self.directory / "favicon.svg").write_text("<svg/>")
        # Even collisions within the compiled tree must not shadow API paths.
        (self.directory / "api").mkdir()
        (self.directory / "api" / "unknown").write_text("not an API response")
        (self.directory / "health").write_text("not health")

        self.events: list[str] = []

        @asynccontextmanager
        async def lifespan(app: FastAPI) -> AsyncIterator[None]:
            self.events.append("startup")
            yield
            self.events.append("shutdown")

        api = FastAPI(lifespan=lifespan)

        @api.get("/health")
        def health() -> dict[str, str]:
            return {"status": "ok"}

        @api.post("/api/example")
        def example() -> dict[str, bool]:
            return {"ok": True}

        self.api = api
        self.application = ProductionFrontend(api, self.directory)

    def test_compiled_assets_and_head(self) -> None:
        with TestClient(self.application) as client:
            self.assertIn("Production frontend", client.get("/").text)
            self.assertEqual(client.head("/").status_code, 200)
            self.assertEqual(client.head("/").content, b"")
            self.assertEqual(client.get("/assets/app.js").text, "console.log(1)")
            self.assertEqual(client.get("/favicon.svg").status_code, 200)
            self.assertEqual(client.get("/assets/missing.js").status_code, 404)

    def test_api_docs_errors_and_methods_are_preserved(self) -> None:
        with TestClient(self.application) as client:
            self.assertEqual(client.get("/health").json(), {"status": "ok"})
            self.assertEqual(client.post("/api/example").json(), {"ok": True})
            self.assertEqual(client.get("/api/example").status_code, 405)
            self.assertEqual(client.post("/health").status_code, 405)
            self.assertEqual(client.get("/api/unknown").status_code, 404)
            self.assertEqual(client.get("/api/unknown").json()["detail"], "Not Found")
            self.assertEqual(client.get("/docs").status_code, 200)
            self.assertIn("/health", client.get("/openapi.json").json()["paths"])

    def test_lifespan_and_development_app_are_unchanged(self) -> None:
        with TestClient(self.application):
            self.assertEqual(self.events, ["startup"])
        self.assertEqual(self.events, ["startup", "shutdown"])
        with TestClient(self.api) as client:
            self.assertEqual(client.get("/").status_code, 404)

    def test_non_public_files_and_traversal_are_not_served(self) -> None:
        (self.directory / "jwt_secret.key").write_text("private")
        with TestClient(self.application) as client:
            self.assertEqual(client.get("/jwt_secret.key").status_code, 404)
            self.assertEqual(
                client.get("/assets/%2e%2e/jwt_secret.key").status_code, 404
            )
            self.assertEqual(client.get("/assets/..%5cjwt_secret.key").status_code, 404)

    def test_unbuilt_frontend_rejected(self) -> None:
        (self.directory / "assets" / "app.js").unlink()
        with self.assertRaises(ValueError):
            validate_frontend(self.directory)
