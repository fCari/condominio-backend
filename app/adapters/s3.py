"""DocumentStore sobre Amazon S3.

docs/vigentes/<nombre> (indexado) | docs/historico/<timestamp>-<nombre> (fuera del prefijo indexado).
"""
from __future__ import annotations

from datetime import datetime, timezone

from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from ..domain import Document, DocumentVersion, NotFoundError

CURRENT_PREFIX = "docs/vigentes/"
HISTORY_PREFIX = "docs/historico/"
TS_LAYOUT = "%Y%m%dT%H%M%SZ"


class S3Store:
    def __init__(self, session, bucket: str, path_style: bool, now=None):
        cfg = BotoConfig(retries={"mode": "standard", "total_max_attempts": 3},
                         s3={"addressing_style": "path" if path_style else "auto"})
        self.client = session.client("s3", config=cfg)
        self.bucket = bucket
        self.now = now or (lambda: datetime.now(timezone.utc))

    def _exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as e:
            if e.response["Error"]["Code"] in ("404", "NotFound", "NoSuchKey"):
                return False
            raise
        return True

    def _archive(self, name: str) -> None:
        self.client.copy_object(
            Bucket=self.bucket,
            CopySource={"Bucket": self.bucket, "Key": CURRENT_PREFIX + name},
            Key=f"{HISTORY_PREFIX}{self.now().strftime(TS_LAYOUT)}-{name}",
            ServerSideEncryption="AES256")

    def put(self, name: str, data: bytes, content_type: str) -> bool:
        key = CURRENT_PREFIX + name
        replaced = self._exists(key)
        if replaced:
            self._archive(name)
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data,
                               ContentType=content_type, ServerSideEncryption="AES256")
        return replaced

    def _objects(self, prefix: str):
        pages = self.client.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket, Prefix=prefix)
        for page in pages:
            yield from page.get("Contents", [])

    def list(self) -> list[Document]:
        docs = []
        for o in self._objects(CURRENT_PREFIX):
            name = o["Key"].removeprefix(CURRENT_PREFIX)
            if name and "/" not in name and name.lower().endswith((".txt", ".md", ".pdf")):
                docs.append(Document(name, o["Size"], o["LastModified"]))
        return docs

    def delete(self, name: str) -> None:
        key = CURRENT_PREFIX + name
        if not self._exists(key):
            raise NotFoundError()
        self._archive(name)
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def versions(self, name: str) -> list[DocumentVersion]:
        out = []
        for o in self._objects(HISTORY_PREFIX):
            ts, sep, rest = o["Key"].removeprefix(HISTORY_PREFIX).partition("-")
            if not sep or rest != name:
                continue
            try:
                at = datetime.strptime(ts, TS_LAYOUT).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            out.append(DocumentVersion(name, o["Key"], o["Size"], at))
        return sorted(out, key=lambda v: v.archived_at, reverse=True)
