from __future__ import annotations

from ..domain import (Document, DocStatus, DocumentVersion, IngestionJob, IngestionStatus,
                      ValidationError)
from ..ports import DocumentStore, KnowledgeBase
from .validate import sanitize_name, validate_upload


def status_for(doc: Document, job: IngestionJob | None) -> DocStatus:
    """Indexado si el último job COMPLETE empezó después de la última modificación."""
    if job is None:
        return DocStatus.PENDING
    if any(doc.name in reason for reason in job.failure_reasons or []):
        return DocStatus.FAILED
    if job.status == IngestionStatus.COMPLETE and doc.updated_at <= job.started_at:
        return DocStatus.INDEXED
    return DocStatus.PENDING


def _require_safe(name: str) -> str:
    if sanitize_name(name) != name:
        raise ValidationError("nombre de archivo inválido")
    return name


class DocumentService:
    def __init__(self, store: DocumentStore, kb: KnowledgeBase, max_bytes: int):
        self.store, self.kb, self.max_bytes = store, kb, max_bytes

    def upload(self, filename: str, data: bytes) -> tuple[str, bool]:
        name, content_type = validate_upload(filename, data, self.max_bytes)
        return name, self.store.put(name, data, content_type)

    def list(self) -> list[Document]:
        docs = self.store.list()
        job = self.kb.latest_sync()
        for d in docs:
            d.status = status_for(d, job)
        return sorted(docs, key=lambda d: d.name)

    def delete(self, name: str) -> None:
        self.store.delete(_require_safe(name))

    def versions(self, name: str) -> list[DocumentVersion]:
        return self.store.versions(_require_safe(name))
