from datetime import datetime, timezone

from app.domain import (Answer, Document, IngestionJob, IngestionStatus, NotFoundError)


def now():
    return datetime.now(timezone.utc)


class FakeStore:
    def __init__(self):
        self.files, self.mod = {}, {}

    def put(self, name, data, content_type):
        replaced = name in self.files
        self.files[name], self.mod[name] = data, now()
        return replaced

    def list(self):
        return [Document(n, len(d), self.mod[n]) for n, d in self.files.items()]

    def delete(self, name):
        if name not in self.files:
            raise NotFoundError()
        del self.files[name]

    def versions(self, name):
        return []


class FakeKB:
    def __init__(self, latest=None):
        self.latest, self.starts = latest, 0

    def ask(self, question, session_id):
        return Answer(answer="respuesta", session_id=session_id)

    def start_sync(self):
        self.starts += 1
        self.latest = IngestionJob("job-1", IngestionStatus.STARTING, started_at=now())
        return self.latest

    def get_sync(self, job_id):
        if self.latest is None or self.latest.id != job_id:
            raise NotFoundError()
        return self.latest

    def latest_sync(self):
        return self.latest
