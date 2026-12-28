"""Request ID, logging, cabeceras de seguridad, CORS y rate limiting."""
import threading
import time
import uuid

from fastapi import Request, Response

from ..logger import log
from .respond import error

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data:; frame-ancestors 'none'",
}


class RateLimiter:
    """Token bucket por IP de origen."""

    def __init__(self, rps: float, burst: int, now=time.monotonic):
        self.rps, self.burst, self.now = rps, burst, now
        self.clients: dict[str, tuple[float, float]] = {}  # ip -> (tokens, último acceso)
        self.cleaned = now()
        self.lock = threading.Lock()

    def allow(self, ip: str) -> bool:
        with self.lock:
            now = self.now()
            if now - self.cleaned > 300:
                self.clients = {k: v for k, v in self.clients.items() if now - v[1] <= 600}
                self.cleaned = now
            tokens, seen = self.clients.get(ip, (float(self.burst), now))
            tokens = min(float(self.burst), tokens + (now - seen) * self.rps)
            ok = tokens >= 1
            self.clients[ip] = (tokens - 1 if ok else tokens, now)
            return ok


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def rate_limited():
    return error(429, "rate_limited", "demasiadas solicitudes, intenta de nuevo en un momento",
                 {"Retry-After": "1"})


def install(app, allowed_origins: list[str], rps: float, burst: int) -> None:
    allowed = set(allowed_origins)
    limiter = RateLimiter(rps, burst)

    async def dispatch(request: Request, call_next) -> Response:
        origin = request.headers.get("origin", "")
        cors = {}
        if origin and origin in allowed:
            cors = {"Access-Control-Allow-Origin": origin, "Vary": "Origin",
                    "Access-Control-Allow-Headers": "Authorization, Content-Type",
                    "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS"}
        if cors and request.method == "OPTIONS":
            response = Response(status_code=204)
        elif request.url.path.startswith("/api/") and not limiter.allow(client_ip(request)):
            response = rate_limited()
        else:
            response = await call_next(request)
        response.headers.update(cors)
        return response

    @app.middleware("http")
    async def pipeline(request: Request, call_next):
        start = time.monotonic()
        request.state.request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        request.state.claims = None
        try:
            response = await dispatch(request, call_next)
        except Exception:
            log.exception("error interno", extra={"attrs": {"request_id": request.state.request_id}})
            response = error(500, "internal", "error interno, intenta nuevamente")
        response.headers.update(SECURITY_HEADERS)

        status, path = response.status_code, request.url.path
        if not (path == "/health" and status < 400):  # evita ruido del health check
            attrs = {"request_id": request.state.request_id, "method": request.method,
                     "path": path, "status": status,
                     "duration_ms": int((time.monotonic() - start) * 1000)}
            if claims := request.state.claims:
                attrs.update(user=claims.subject, role=claims.role.value)
            (log.error if status >= 500 else log.info)("http_request", extra={"attrs": attrs})
        return response
