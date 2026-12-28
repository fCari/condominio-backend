"""KnowledgeBase con Bedrock Knowledge Bases: RetrieveAndGenerate (chat) e ingestion jobs.

Con BEDROCK_MODE=mock solo cambian los endpoints (AWS_ENDPOINT_URL_BEDROCK_AGENT*).
"""
import posixpath

from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from ..domain import (ZERO_TIME, Answer, IngestionJob, IngestionStats, NotFoundError, Source,
                      SyncInProgressError)

# $search_results$ y $query$ son placeholders obligatorios de Bedrock.
SYSTEM_PROMPT = """Eres el asistente virtual del Condominio Los Olivos. Responde SIEMPRE en español, de forma clara y breve.

REGLAS ESTRICTAS:
1. Responde SOLO con base en los documentos oficiales proporcionados en los resultados de búsqueda. No uses conocimiento externo ni supongas.
2. Si los documentos no contienen la información, responde exactamente: "No tengo información sobre eso en los documentos del condominio. Te recomiendo consultar con la administración." No inventes.
3. En preguntas de emergencia (sismo, incendio, fuga de gas, emergencia médica) cita el protocolo textual tal como aparece en el documento y NO añadas instrucciones que no estén escritas.
4. Si hay versiones contradictorias, prioriza la norma más reciente indicada en los documentos.

Documentos:
$search_results$

Pregunta del residente: $query$"""


def _code(e: ClientError) -> str:
    return e.response["Error"]["Code"]


def _file_from_location(location: dict | None) -> str:
    uri = ((location or {}).get("s3Location") or {}).get("uri")
    return posixpath.basename(uri.rstrip("/")) if uri else ""


def _truncate(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n] + "…"


def _from_job(j: dict | None) -> IngestionJob:
    if not j:
        return IngestionJob()
    s = j.get("statistics") or {}
    return IngestionJob(
        id=j.get("ingestionJobId", ""),
        status=j.get("status", ""),
        failure_reasons=j.get("failureReasons") or [],
        started_at=j.get("startedAt") or ZERO_TIME,
        updated_at=j.get("updatedAt") or ZERO_TIME,
        stats=IngestionStats(
            scanned=s.get("numberOfDocumentsScanned", 0),
            new=s.get("numberOfNewDocumentsIndexed", 0),
            modified=s.get("numberOfModifiedDocumentsIndexed", 0),
            deleted=s.get("numberOfDocumentsDeleted", 0),
            failed=s.get("numberOfDocumentsFailed", 0)))


class BedrockKB:
    def __init__(self, session, kb_id: str, ds_id: str, model_arn: str):
        cfg = BotoConfig(retries={"mode": "standard", "total_max_attempts": 3},
                         connect_timeout=5, read_timeout=45)
        self.runtime = session.client("bedrock-agent-runtime", config=cfg)
        self.agent = session.client("bedrock-agent", config=cfg)
        self.kb_id, self.ds_id, self.model_arn = kb_id, ds_id, model_arn

    def ask(self, question: str, session_id: str) -> Answer:
        try:
            out = self._retrieve_and_generate(question, session_id)
        except ClientError as e:
            # Las sesiones de Bedrock expiran por inactividad: reintentar una vez sin sesión.
            if not session_id or _code(e) not in ("ValidationException", "ResourceNotFoundException"):
                raise
            out = self._retrieve_and_generate(question, "")

        sources, seen = [], set()
        for citation in out.get("citations", []):
            for ref in citation.get("retrievedReferences", []):
                file = _file_from_location(ref.get("location"))
                if not file or file in seen:
                    continue
                seen.add(file)
                text = (ref.get("content") or {}).get("text", "")
                sources.append(Source(file, _truncate(text, 240)))
        return Answer(answer=(out.get("output") or {}).get("text", ""), sources=sources,
                      session_id=out.get("sessionId", ""))

    def _retrieve_and_generate(self, question: str, session_id: str) -> dict:
        params = {
            "input": {"text": question},
            "retrieveAndGenerateConfiguration": {
                "type": "KNOWLEDGE_BASE",
                "knowledgeBaseConfiguration": {
                    "knowledgeBaseId": self.kb_id,
                    "modelArn": self.model_arn,
                    "retrievalConfiguration": {
                        "vectorSearchConfiguration": {"numberOfResults": 5}},
                    "generationConfiguration": {
                        "promptTemplate": {"textPromptTemplate": SYSTEM_PROMPT},
                        "inferenceConfig": {
                            "textInferenceConfig": {"temperature": 0.1, "maxTokens": 600}},
                    },
                },
            },
        }
        if session_id:
            params["sessionId"] = session_id
        return self.runtime.retrieve_and_generate(**params)

    def start_sync(self) -> IngestionJob:
        try:
            out = self.agent.start_ingestion_job(knowledgeBaseId=self.kb_id, dataSourceId=self.ds_id)
        except ClientError as e:
            if _code(e) == "ConflictException":
                raise SyncInProgressError() from e
            raise
        return _from_job(out.get("ingestionJob"))

    def get_sync(self, job_id: str) -> IngestionJob:
        try:
            out = self.agent.get_ingestion_job(
                knowledgeBaseId=self.kb_id, dataSourceId=self.ds_id, ingestionJobId=job_id)
        except ClientError as e:
            if _code(e) == "ResourceNotFoundException":
                raise NotFoundError() from e
            raise
        return _from_job(out.get("ingestionJob"))

    def latest_sync(self) -> IngestionJob | None:
        out = self.agent.list_ingestion_jobs(
            knowledgeBaseId=self.kb_id, dataSourceId=self.ds_id, maxResults=1,
            sortBy={"attribute": "STARTED_AT", "order": "DESCENDING"})
        summaries = out.get("ingestionJobSummaries", [])
        # El detalle incluye failureReasons.
        return self.get_sync(summaries[0]["ingestionJobId"]) if summaries else None
