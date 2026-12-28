"""Configuración 12-factor desde variables de entorno."""
import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


@dataclass
class Config:
    env: str
    port: str
    static_dir: str
    log_level: str
    tls_mode: str
    jwt_secret: str
    jwt_ttl_hours: int
    resident_hash: str
    admin_hash: str
    aws_region: str
    docs_bucket: str
    s3_path_style: bool
    bedrock_mode: str
    knowledge_base_id: str
    data_source_id: str
    model_arn: str
    allowed_origins: list[str]
    rate_limit_rps: float
    rate_limit_burst: int
    max_upload_bytes: int = 5 << 20
    chat_timeout: float = 45.0


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key) or default


def _env_int(key: str, default: int) -> int:
    v = os.environ.get(key, "")
    return int(v) if re.fullmatch(r"[+-]?[0-9]+", v) else default


def load() -> Config:
    load_dotenv(ENV_FILE, override=False)
    region = _env("AWS_REGION", "us-east-1")
    c = Config(
        env=_env("APP_ENV", "dev"),
        port=_env("PORT", "8080"),
        static_dir=_env("STATIC_DIR"),
        log_level=_env("LOG_LEVEL", "info"),
        tls_mode=_env("TLS_MODE", "off"),
        jwt_secret=_env("JWT_SECRET"),
        jwt_ttl_hours=_env_int("JWT_TTL_HOURS", 8),
        resident_hash=_env("AUTH_RESIDENT_HASH"),
        admin_hash=_env("AUTH_ADMIN_HASH"),
        aws_region=region,
        docs_bucket=_env("DOCS_BUCKET"),
        s3_path_style=bool(_env("AWS_ENDPOINT_URL_S3") or _env("AWS_ENDPOINT_URL")),
        bedrock_mode=_env("BEDROCK_MODE", "aws"),
        knowledge_base_id=_env("BEDROCK_KB_ID"),
        data_source_id=_env("BEDROCK_DS_ID"),
        model_arn=_env("BEDROCK_MODEL_ARN",
                       f"arn:aws:bedrock:{region}::foundation-model/amazon.nova-lite-v1:0"),
        allowed_origins=[o.strip() for o in _env("CORS_ORIGINS").split(",") if o.strip()],
        rate_limit_rps=float(_env_int("RATE_LIMIT_RPS", 10)),
        rate_limit_burst=_env_int("RATE_LIMIT_BURST", 20),
    )
    validate(c)
    return c


def validate(c: Config) -> None:
    errs = [f"falta variable requerida {n}" for n, v in (
        ("DOCS_BUCKET", c.docs_bucket), ("BEDROCK_KB_ID", c.knowledge_base_id),
        ("BEDROCK_DS_ID", c.data_source_id)) if not v]
    if len(c.jwt_secret.encode()) < 32:
        errs.append("JWT_SECRET debe tener al menos 32 caracteres")
    if c.env not in ("dev", "prod"):
        errs.append("APP_ENV debe ser dev o prod")
    if c.bedrock_mode not in ("mock", "aws"):
        errs.append("BEDROCK_MODE debe ser mock o aws")
    if c.tls_mode not in ("off", "selfsigned"):
        errs.append("TLS_MODE debe ser off o selfsigned")
    if c.env == "prod" and not (c.resident_hash and c.admin_hash):
        errs.append("en prod AUTH_RESIDENT_HASH y AUTH_ADMIN_HASH son obligatorios")
    if errs:
        raise ValueError("\n".join(errs))
