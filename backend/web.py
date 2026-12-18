"""Single-origin production entry point. Development can still run backend.main:app."""
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import auth
from backend.main import app as api

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
PAGES = ("/", "/login", "/dashboard", "/reconciliation", "/investigation", "/reports", "/admin")


def create_app(dist: Path = DIST):
    index = dist / "index.html"
    icon = dist / "favicon.ico"
    if not index.is_file() or not icon.is_file():
        raise RuntimeError("Build the frontend before starting the web service.")

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    if os.getenv("RENDER") == "true":
        host = os.getenv("RENDER_EXTERNAL_HOSTNAME")
        if not host or "*" in host or auth.CORS_ORIGINS or os.getenv("COOKIE_SECURE") != "1":
            raise RuntimeError("Render requires its public hostname, secure cookies and empty CORS origins.")
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host], www_redirect=False)

    @app.get("/healthz")
    async def liveness():
        # Frequent platform probes must not keep serverless databases awake.
        return {"status": "ok"}

    async def page():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    @app.api_route("/favicon.ico", methods=["GET", "HEAD"])
    async def favicon():
        return FileResponse(icon, media_type="image/x-icon")

    for path in PAGES:
        app.add_api_route(path, page, methods=["GET", "HEAD"])
        if path != "/":
            app.add_api_route(path + "/", page, methods=["GET", "HEAD"])

    app.mount("/assets", StaticFiles(directory=dist / "assets"))
    # Mount the same router twice so authorization, error handling and legacy URLs agree.
    app.mount("/api", api)
    app.mount("/", api)
    return app
