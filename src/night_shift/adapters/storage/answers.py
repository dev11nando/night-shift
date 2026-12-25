from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from night_shift.adapters.storage.models import FormAnswer


class AnswersRepository:
    """Suas respostas salvas para os formulários de candidatura."""

    def __init__(self, session: Session) -> None:
        self.s = session

    def bank(self) -> dict[str, str]:
        return {a.key: a.value for a in self.s.scalars(select(FormAnswer))}

    def specific(self) -> Sequence[FormAnswer]:
        """Respostas para perguntas específicas (fora dos assuntos), por texto da pergunta."""
        q = select(FormAnswer).where(FormAnswer.key.startswith("q:")).order_by(FormAnswer.label)
        return self.s.scalars(q).all()

    def save(self, key: str, label: str, value: str) -> None:
        """Grava ou troca; ``value`` vazio apaga."""
        row = self.s.get(FormAnswer, key)
        if not value:
            if row is not None:
                self.s.delete(row)
        elif row is None:
            self.s.add(FormAnswer(key=key, label=label[:500], value=value))
        else:
            row.value = value
        self.s.flush()
