"""Construye la aplicación FastAPI: middlewares, rutas y manejo de errores."""
from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse
from starlette.exceptions import HTTPException

from ..domain import NotFoundError, SyncInProgressError, UnauthorizedError, ValidationError
from ..logger import log
from . import middleware, routes
from .respond import error
from .static import spa


def create_app(*, auth, chat, docs, sync, max_upload: int, chat_timeout: float,
               allowed_origins: list[str] = (), static_dir: str = "",
               rate_rps: float = 10, rate_burst: int = 20) -> FastAPI:
    # Sin /docs ni /openapi.json: el backend original no los expone.
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.state.auth, app.state.chat, app.state.docs, app.state.sync = auth, chat, docs, sync
    app.state.max_upload, app.state.chat_timeout = max_upload, chat_timeout
    app.state.login_limiter = middleware.RateLimiter(5.0 / 60, 5)
    middleware.install(app, list(allowed_origins), rate_rps, rate_burst)
    for router in (routes.public, routes.authed, routes.admin):
        app.include_router(router)

    def rid(request: Request):
        return request.state.request_id

    @app.exception_handler(routes.HTTPFail)
    async def http_fail(_, exc):
        return exc.response

    @app.exception_handler(ValidationError)
    async def validation(_, exc):
        return error(exc.status, "invalid_request", exc.msg)

    @app.exception_handler(NotFoundError)
    async def not_found(_, __):
        return error(404, "not_found", "recurso no encontrado")

    @app.exception_handler(SyncInProgressError)
    async def sync_busy(_, __):
        return error(409, "sync_in_progress", "ya hay una sincronización en curso")

    @app.exception_handler(UnauthorizedError)
    async def unauthorized(_, __):
        return error(401, "unauthorized", "credenciales inválidas")

    @app.exception_handler(TimeoutError)
    async def timeout(request, exc):
        log.warning("timeout", extra={"attrs": {"request_id": rid(request), "err": repr(exc)}})
        return error(504, "timeout", "el servicio tardó demasiado en responder")

    static = spa(static_dir) if static_dir else None

    @app.exception_handler(HTTPException)
    async def routing(request, exc):
        if exc.status_code == 404:
            return static(request) if static else PlainTextResponse("404 page not found\n", 404)
        return Response(status_code=exc.status_code, headers=exc.headers)

    return app
