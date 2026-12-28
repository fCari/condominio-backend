import threading

from ..domain import IngestionJob, SyncInProgressError
from ..ports import KnowledgeBase


class SyncService:
    """Evita ejecuciones simultáneas: lock local (esta réplica) + último job en Bedrock
    (otras réplicas) + ConflictException del propio servicio."""

    def __init__(self, kb: KnowledgeBase):
        self.kb = kb
        self._lock = threading.Lock()

    def start(self) -> IngestionJob:
        with self._lock:
            latest = self.kb.latest_sync()
            if latest is not None and latest.active():
                raise SyncInProgressError(latest)
            return self.kb.start_sync()

    def status(self, job_id: str) -> IngestionJob | None:
        return self.kb.get_sync(job_id) if job_id else self.kb.latest_sync()
