from ..domain import Answer, ValidationError
from ..ports import KnowledgeBase

MAX_QUESTION_CHARS = 1000


class ChatService:
    def __init__(self, kb: KnowledgeBase):
        self.kb = kb

    def ask(self, question: str, session_id: str) -> Answer:
        question = question.strip()
        if not question:
            raise ValidationError("la pregunta no puede estar vacía")
        if len(question) > MAX_QUESTION_CHARS:
            raise ValidationError("la pregunta supera los 1000 caracteres")
        answer = self.kb.ask(question, session_id)
        if answer.sources is None:
            answer.sources = []
        return answer
