import threading
import time
from datetime import datetime, timedelta, timezone

import boto3
import jwt
import pytest
from moto import mock_aws

from app.adapters.auth import JWTAuth, User, hash_password
from app.adapters.s3 import S3Store
from app.domain import (Document, IngestionJob, Role, SyncInProgressError, UnauthorizedError,
                        ValidationError)
from app.services.documents import status_for
from app.services.sync import SyncService
from app.services.validate import sanitize_name, validate_upload

from .fakes import FakeKB

SECRET = "0123456789abcdef0123456789abcdef"


def test_jwt():
    a = JWTAuth(SECRET, 3600, {"admin": User(hash_password("pw-admin"), Role.ADMIN)})
    token, role = a.login("admin", "pw-admin")
    assert role == Role.ADMIN and a.verify(token).subject == "admin"
    for u, p in (("admin", "mala"), ("nadie", "pw-admin"), ("", "")):
        with pytest.raises(UnauthorizedError):
            a.login(u, p)
    claims = {"role": "admin", "iss": "condo-assistant", "exp": int(time.time()) + 3600}
    for bad in (token[:-4] + "xxxx", jwt.encode(claims, None, algorithm="none"),
                jwt.encode(claims, "z" * 32, algorithm="HS256")):
        with pytest.raises(UnauthorizedError):
            a.verify(bad)
    a.now = lambda: time.time() + 7200
    with pytest.raises(UnauthorizedError):
        a.verify(token)


@pytest.mark.parametrize("raw,want", [
    ("mudanzas.txt", "mudanzas.txt"), ("../../etc/passwd.txt", "passwd.txt"),
    ("..\\..\\windows\\x.txt", "x.txt"), ("norma de mascotas.txt", "norma-de-mascotas.txt"),
    ("ñandú<script>.md", "and_script_.md"), (".hidden.txt", "hidden.txt")])
def test_sanitize(raw, want):
    assert sanitize_name(raw) == want


@pytest.mark.parametrize("raw", ["", "..", "/", "...."])
def test_sanitize_bad(raw):
    with pytest.raises(ValidationError):
        sanitize_name(raw)


@pytest.mark.parametrize("name,data,status", [
    ("a.txt", "hola ñandú".encode(), 0), ("a.md", b"# t", 0), ("a.pdf", b"%PDF-1.7", 0),
    ("a.exe", b"x", 415), ("a.txt", b"", 400), ("a.txt", b"a" * 1025, 413),
    ("a.txt", b"\xe1\xe9\xed", 400), ("a.pdf", b"hola", 415), ("a.txt", b"%PDF-1.4", 415),
    ("a.txt", b"ab\x00cd", 415)])
def test_validate(name, data, status):
    if not status:
        validate_upload(name, data, 1024)
        return
    with pytest.raises(ValidationError) as e:
        validate_upload(name, data, 1024)
    assert e.value.status == status


def test_status_for():
    now = datetime.now(timezone.utc)
    old = Document("a.txt", 1, now - timedelta(hours=1))
    done = IngestionJob(status="COMPLETE", started_at=now - timedelta(minutes=1))
    assert status_for(old, None) == "PENDING"
    assert status_for(old, done) == "INDEXED"
    assert status_for(Document("a.txt", 1, now), done) == "PENDING"
    assert status_for(old, IngestionJob(status="COMPLETE", started_at=now,
                                        failure_reasons=["a.txt: vacío"])) == "FAILED"


def test_concurrent_sync():
    kb = FakeKB()
    service, results = SyncService(kb), []

    def run():
        try:
            service.start()
            results.append("ok")
        except SyncInProgressError:
            results.append("conflict")

    threads = [threading.Thread(target=run) for _ in range(10)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("ok") == 1 and results.count("conflict") == 9


@mock_aws
def test_s3_store(monkeypatch):
    for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(k, "test")
    session = boto3.Session(region_name="us-east-1")
    session.client("s3").create_bucket(Bucket="bucket-test")
    tick = [datetime(2026, 1, 1, 10, tzinfo=timezone.utc)]

    def clock():
        tick[0] += timedelta(seconds=1)
        return tick[0]

    store = S3Store(session, "bucket-test", True, now=clock)
    assert store.put("a.txt", b"v1", "text/plain") is False
    assert store.put("a.txt", b"v2", "text/plain") is True
    assert len(store.versions("a.txt")) == 1
    store.delete("a.txt")
    assert len(store.versions("a.txt")) == 2 and store.list() == []
