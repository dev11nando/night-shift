"""Contatos do LinkedIn e material de entrevista."""

from collections.abc import Iterable

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from night_shift.adapters.storage.models import Contact, InterviewMaterial, utcnow
from night_shift.domain.connections import Connection, same_employer


class ContactsRepository:
    def __init__(self, session: Session) -> None:
        self.s = session

    def count(self) -> int:
        return self.s.scalar(select(func.count(Contact.id))) or 0

    def replace(self, connections: Iterable[Connection]) -> int:
        """O arquivo do LinkedIn traz a lista inteira: a nova toma o lugar da antiga."""
        self.clear()
        self.s.add_all(Contact(**vars(c)) for c in connections)
        self.s.flush()
        return self.count()

    def clear(self) -> None:
        self.s.execute(delete(Contact))

    def at(self, company: str) -> list[Contact]:
        rows = self.s.scalars(select(Contact).order_by(Contact.name))
        return [c for c in rows if same_employer(c.company, company)]


class InterviewRepository:
    def __init__(self, session: Session) -> None:
        self.s = session

    def get(self, job_id: int) -> InterviewMaterial | None:
        return self.s.scalars(
            select(InterviewMaterial).where(InterviewMaterial.job_id == job_id)
        ).one_or_none()

    def save(self, job_id: int, content: dict) -> InterviewMaterial:
        row = self.get(job_id) or InterviewMaterial(job_id=job_id)
        row.content, row.created_at = content, utcnow()
        self.s.add(row)
        self.s.flush()
        return row
