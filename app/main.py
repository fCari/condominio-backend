"""Condo Assistant API: wiring de dependencias, servidor HTTP y apagado ordenado."""
import argparse
import datetime as dt
import ipaddress
import os
import ssl
import sys
import tempfile
import urllib.request

import boto3
import uvicorn

from . import config
from .adapters.auth import JWTAuth, User, hash_password
from .adapters.bedrock import BedrockKB
from .adapters.s3 import S3Store
from .api.app import create_app
from .domain import Role
from .logger import log, setup_logger
from .services.chat import ChatService
from .services.documents import DocumentService
from .services.sync import SyncService

VERSION = os.environ.get("APP_VERSION", "dev")
COMMIT = os.environ.get("APP_COMMIT", "unknown")


def build_users(cfg: config.Config) -> dict[str, User]:
    """En dev, si no hay hash configurado usa contraseñas por defecto."""
    def make(hashed: str, dev_default: str, role: Role) -> User:
        if hashed:
            return User(hashed.encode(), role)
        if cfg.env != "dev":
            raise ValueError("hash de contraseña requerido fuera de dev")
        return User(hash_password(dev_default), role)

    return {"resident": make(cfg.resident_hash, "resident123", Role.RESIDENT),
            "admin": make(cfg.admin_hash, "admin123", Role.ADMIN)}


def build_app(cfg: config.Config):
    session = boto3.Session(region_name=cfg.aws_region)
    store = S3Store(session, cfg.docs_bucket, cfg.s3_path_style)
    kb = BedrockKB(session, cfg.knowledge_base_id, cfg.data_source_id, cfg.model_arn)
    return create_app(
        auth=JWTAuth(cfg.jwt_secret, cfg.jwt_ttl_hours * 3600, build_users(cfg)),
        chat=ChatService(kb),
        docs=DocumentService(store, kb, cfg.max_upload_bytes),
        sync=SyncService(kb),
        max_upload=cfg.max_upload_bytes, chat_timeout=cfg.chat_timeout,
        allowed_origins=cfg.allowed_origins, static_dir=cfg.static_dir,
        rate_rps=cfg.rate_limit_rps, rate_burst=cfg.rate_limit_burst)


def self_signed(directory: str) -> tuple[str, str]:
    """Certificado efímero (cifra sin ALB; el navegador mostrará advertencia)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "condo-assistant")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(hours=1))
            .not_valid_after(now + dt.timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName([
                x509.DNSName("localhost"),
                x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = os.path.join(directory, "cert.pem"), os.path.join(directory, "key.pem")
    with open(cert_path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(key_path, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM,
                                  serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    return cert_path, key_path


def healthcheck() -> int:
    scheme = "https" if os.environ.get("TLS_MODE") == "selfsigned" else "http"
    url = f"{scheme}://127.0.0.1:{os.environ.get('PORT') or '8080'}/health"
    # Solo loopback: omitir la verificación del certificado autofirmado es seguro aquí.
    ctx = ssl._create_unverified_context() if scheme == "https" else None
    try:
        with urllib.request.urlopen(url, timeout=2, context=ctx) as res:
            return 0 if res.status == 200 else 1
    except OSError:
        return 1


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-healthcheck", "--healthcheck", action="store_true",
                        help="consulta /health local y sale")
    if parser.parse_args().healthcheck:
        sys.exit(healthcheck())
    try:
        cfg = config.load()
    except ValueError as e:
        sys.exit(f"fatal: configuración inválida: {e}")
    setup_logger(cfg.log_level)
    app = build_app(cfg)

    with tempfile.TemporaryDirectory() as tmp:
        tls = {}
        if cfg.tls_mode == "selfsigned":
            tls["ssl_certfile"], tls["ssl_keyfile"] = self_signed(tmp)
        log.info("servidor iniciado", extra={"attrs": {
            "addr": f":{cfg.port}", "version": VERSION, "commit": COMMIT, "env": cfg.env,
            "bedrock_mode": cfg.bedrock_mode, "tls": cfg.tls_mode}})
        uvicorn.run(app, host="0.0.0.0", port=int(cfg.port), access_log=False,
                    log_level="warning", proxy_headers=False, server_header=False,
                    timeout_keep_alive=60, timeout_graceful_shutdown=15, **tls)


if __name__ == "__main__":
    main()
