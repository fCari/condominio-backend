from app import config


def test_loads_dotenv_without_overriding_process_environment(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DOCS_BUCKET=file-bucket\n"
        "BEDROCK_KB_ID=file-kb\n"
        "BEDROCK_DS_ID=file-ds\n"
        f"JWT_SECRET={'x' * 32}\n"
    )
    monkeypatch.setattr(config, "ENV_FILE", env_file)
    for key in (
        "APP_ENV", "PORT", "STATIC_DIR", "LOG_LEVEL", "TLS_MODE", "JWT_SECRET",
        "JWT_TTL_HOURS", "AUTH_RESIDENT_HASH", "AUTH_ADMIN_HASH", "AWS_REGION",
        "AWS_ENDPOINT_URL_S3", "AWS_ENDPOINT_URL", "DOCS_BUCKET", "BEDROCK_MODE",
        "BEDROCK_KB_ID", "BEDROCK_DS_ID", "BEDROCK_MODEL_ARN", "CORS_ORIGINS",
        "RATE_LIMIT_RPS", "RATE_LIMIT_BURST",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DOCS_BUCKET", "process-bucket")

    cfg = config.load()

    assert cfg.docs_bucket == "process-bucket"
    assert cfg.knowledge_base_id == "file-kb"
    assert cfg.data_source_id == "file-ds"
    assert cfg.jwt_secret == "x" * 32
