import logging
import uuid

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import RequestResponseEndpoint

from mos import __version__
from mos.api.routes import (
    actions,
    admin,
    ai_visibility,
    auth,
    backlinks,
    competitors,
    content,
    creative,
    dashboard,
    google_ads,
    google_connect,
    health,
    integrations,
    knowledge,
    me,
    merchant_center,
    opportunities,
    rankings,
    reconciliation,
    search_console,
    system,
    webhooks,
    website,
)
from mos.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Marketing OS API", version=__version__, docs_url=None if settings.env == "prod" else "/docs"
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(me.router)
    app.include_router(admin.router)
    app.include_router(system.router)
    app.include_router(google_connect.router)  # before integrations' /{cid} routes
    app.include_router(integrations.router)
    app.include_router(webhooks.router)
    app.include_router(dashboard.router)
    app.include_router(actions.router)
    app.include_router(rankings.router)
    app.include_router(search_console.router)
    app.include_router(merchant_center.router)
    app.include_router(google_ads.router)
    app.include_router(website.router)
    app.include_router(reconciliation.router)
    app.include_router(knowledge.router)
    app.include_router(content.router)
    app.include_router(ai_visibility.router)
    app.include_router(backlinks.router)
    app.include_router(competitors.router)
    app.include_router(opportunities.router)
    app.include_router(creative.router)
    logging.getLogger(__name__).info("api started env=%s", settings.env)
    return app


app = create_app()
