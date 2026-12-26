import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (activity, admin, agents, auth, billing, campaigns, connections, conversations, crm, health,
                            knowledge, numbers, reports, voices, webhooks, workspaces)
from app.core.config import settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging, correlation_id

import app.core.tenancy  # noqa: F401  (registers tenant-isolation session hooks)


def create_app() -> FastAPI:
    settings.assert_production_safe()
    configure_logging("DEBUG" if settings.debug else "INFO")
    app = FastAPI(title="Auralink API", version="0.1.0",
                  docs_url=None if settings.is_production else "/docs",
                  redoc_url=None if settings.is_production else "/redoc",
                  openapi_url=None if settings.is_production else "/openapi.json")

    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "X-Workspace-Id", "X-Requested-With", "X-Request-Id"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        cid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        cid = "".join(ch for ch in cid if ch.isalnum() or ch in "-_")[:40]
        request.state.correlation_id = cid
        token = correlation_id.set(cid)
        try:
            response = await call_next(request)
        finally:
            correlation_id.reset(token)
        response.headers["X-Request-Id"] = cid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    install_error_handlers(app)
    for r in (health, auth, workspaces, billing, activity, connections, admin, webhooks, agents, voices, knowledge,
              numbers, conversations, crm, campaigns, reports):
        app.include_router(r.router, prefix="/api/v1")
    app.include_router(voices.admin_router, prefix="/api/v1")
    return app


app = create_app()
