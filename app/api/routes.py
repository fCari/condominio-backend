"""Endpoints. Traducen HTTP ↔ casos de uso.

El cuerpo se lee a mano (sin modelos Pydantic en la firma) para conservar los mismos
códigos y mensajes de error, y para no procesar el cuerpo antes de autenticar.
"""
import asyncio
import json

from fastapi import APIRouter, Depends, Request, Response
from starlette.datastructures import UploadFile

from ..domain import Claims, DocStatus, Role, SyncInProgressError, ValidationError
from ..logger import log
from .middleware import RateLimiter, client_ip, rate_limited
from .respond import JSON, error


class HTTPFail(Exception):
    def __init__(self, response):
        self.response = response


def authenticate(request: Request) -> Claims:
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ")
    if not header.startswith("Bearer ") or not token:
        raise HTTPFail(error(401, "unauthorized", "falta el token de autenticación"))
    try:
        claims = request.app.state.auth.verify(token)
    except Exception:
        raise HTTPFail(error(401, "unauthorized", "token inválido o expirado")) from None
    request.state.claims = claims
    return claims


def require_admin(claims: Claims = Depends(authenticate)) -> None:
    if claims.role != Role.ADMIN:
        raise HTTPFail(error(403, "forbidden", "no tienes permisos para esta operación"))


async def read_limited(request: Request, limit: int) -> bytes | None:
    """Lee el cuerpo completo; None si supera el límite."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            return None
    return bytes(body)


async def decode(request: Request, *fields: str) -> dict[str, str]:
    """JSON estricto como el original: campos desconocidos o de tipo incorrecto → 400."""
    invalid = ValidationError("JSON inválido")
    raw = await read_limited(request, 64 << 10)
    if raw is None:
        raise invalid
    try:
        value, _ = json.JSONDecoder().raw_decode(raw.decode("utf-8", "replace").lstrip(" \t\r\n"))
    except (ValueError, RecursionError):
        raise invalid from None
    out = dict.fromkeys(fields, "")
    if value is None:
        return out
    if not isinstance(value, dict):
        raise invalid
    names = {f.lower(): f for f in fields}  # Go compara nombres sin distinguir mayúsculas
    for key, v in value.items():
        name = names.get(key.lower())
        if name is None or not (v is None or isinstance(v, str)):
            raise invalid
        if v is not None:
            out[name] = v
    return out


public = APIRouter()
authed = APIRouter(prefix="/api", dependencies=[Depends(authenticate)])
admin = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])


@public.get("/health")
async def health():
    return JSON({"status": "ok"})


# Login con límite más estricto (fuerza bruta): ~5 intentos por minuto por IP.
def login_limit(request: Request) -> None:
    limiter: RateLimiter = request.app.state.login_limiter
    if not limiter.allow(client_ip(request)):
        raise HTTPFail(rate_limited())


@public.post("/api/auth/login", dependencies=[Depends(login_limit)])
async def login(request: Request):
    data = await decode(request, "username", "password")
    try:
        token, role = await asyncio.to_thread(
            request.app.state.auth.login, data["username"], data["password"])
    except Exception:
        log.warning("login fallido", extra={"attrs": {
            "user": data["username"], "request_id": request.state.request_id}})
        raise
    return JSON({"token": token, "role": role, "username": data["username"]})


@authed.post("/chat")
async def chat(request: Request):
    data = await decode(request, "question", "sessionId")
    state = request.app.state
    answer = await asyncio.wait_for(
        asyncio.to_thread(state.chat.ask, data["question"], data["sessionId"]),
        state.chat_timeout)
    return JSON(answer.to_dict())


# Las rutas "def" corren en un hilo aparte: boto3 es bloqueante.
@admin.get("/documents")
def list_documents(request: Request):
    return JSON({"documents": [d.to_dict() for d in request.app.state.docs.list()]})


@admin.post("/documents")
async def upload_document(request: Request):
    state = request.app.state
    missing = ValidationError("adjunta un archivo en el campo 'file' (máx. 5 MB)")
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise missing
    body = await read_limited(request, state.max_upload + (1 << 20))
    if body is None:
        raise missing
    request._body = body  # el parser multipart reutiliza el cuerpo ya limitado
    try:
        form = await request.form()
    except Exception:
        raise missing from None
    file = form.get("file")
    if not isinstance(file, UploadFile) or not file.filename:
        raise missing
    data = await file.read(state.max_upload + 1)
    name, replaced = await asyncio.to_thread(state.docs.upload, file.filename, data)
    return JSON({"name": name, "replaced": replaced, "status": DocStatus.PENDING}, status_code=201)


# ":path" para que un nombre con %2F responda 400 (nombre inválido) y no 404.
@admin.get("/documents/{name:path}/versions")
def document_versions(name: str, request: Request):
    return JSON({"versions": [v.to_dict() for v in request.app.state.docs.versions(name)]})


@admin.delete("/documents/{name:path}")
def delete_document(name: str, request: Request):
    request.app.state.docs.delete(name)
    return Response(status_code=204)


@admin.post("/sync")
def start_sync(request: Request):
    try:
        job = request.app.state.sync.start()
    except SyncInProgressError as e:
        return JSON({"error": {"code": "sync_in_progress",
                               "message": "ya hay una sincronización en curso"},
                     "job": e.job.to_dict()}, status_code=409)
    return JSON({"job": job.to_dict()}, status_code=202)


@admin.get("/sync/status")
def sync_status(request: Request):
    job = request.app.state.sync.status(request.query_params.get("jobId", ""))
    return JSON({"job": job.to_dict() if job else None})
