"""Entidades y errores del negocio. No depende de nada externo."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum

ZERO_TIME = datetime(1, 1, 1, tzinfo=timezone.utc)


def fmt_time(t: datetime) -> str:
    """RFC 3339 con el mismo formato que Go (sin ceros sobrantes, 'Z' para UTC)."""
    s = f"{t.year:04d}-{t:%m-%dT%H:%M:%S}"
    if t.microsecond:
        s += f".{t.microsecond:06d}".rstrip("0")
    off = t.strftime("%z")
    return s + ("Z" if off in ("", "+0000") else f"{off[:3]}:{off[3:5]}")


class Role(StrEnum):
    RESIDENT = "resident"
    ADMIN = "admin"


@dataclass(frozen=True)
class Claims:
    subject: str
    role: Role


class DocStatus(StrEnum):
    INDEXED = "INDEXED"
    PENDING = "PENDING"
    FAILED = "FAILED"


@dataclass
class Document:
    name: str
    size: int
    updated_at: datetime
    status: str = ""

    def to_dict(self):
        return {"name": self.name, "size": self.size,
                "updatedAt": fmt_time(self.updated_at), "status": self.status}


@dataclass
class DocumentVersion:
    name: str
    key: str
    size: int
    archived_at: datetime

    def to_dict(self):
        return {"name": self.name, "key": self.key, "size": self.size,
                "archivedAt": fmt_time(self.archived_at)}


@dataclass
class Source:
    file: str
    snippet: str


@dataclass
class Answer:
    answer: str = ""
    sources: list[Source] | None = None
    session_id: str = ""

    def to_dict(self):
        return {"answer": self.answer,
                "sources": [{"file": s.file, "snippet": s.snippet} for s in self.sources or []],
                "sessionId": self.session_id}


class IngestionStatus(StrEnum):
    STARTING = "STARTING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"


@dataclass
class IngestionStats:
    scanned: int = 0
    new: int = 0
    modified: int = 0
    deleted: int = 0
    failed: int = 0

    def indexed(self) -> int:
        return self.new + self.modified


@dataclass
class IngestionJob:
    id: str = ""
    status: str = ""
    stats: IngestionStats = field(default_factory=IngestionStats)
    failure_reasons: list[str] | None = None
    started_at: datetime = ZERO_TIME
    updated_at: datetime = ZERO_TIME

    def active(self) -> bool:
        return self.status in (IngestionStatus.STARTING, IngestionStatus.IN_PROGRESS,
                               IngestionStatus.STOPPING)

    def to_dict(self):
        return {"id": self.id, "status": self.status, "stats": vars(self.stats).copy(),
                "failureReasons": self.failure_reasons,
                "startedAt": fmt_time(self.started_at), "updatedAt": fmt_time(self.updated_at)}


class NotFoundError(Exception):
    pass


class SyncInProgressError(Exception):
    def __init__(self, job: IngestionJob | None = None):
        super().__init__("ya hay una sincronización en curso")
        self.job = job or IngestionJob()


class UnauthorizedError(Exception):
    pass


class ValidationError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.msg, self.status = msg, status
