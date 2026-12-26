"""API do material de entrevista e dos contatos do LinkedIn. Nada daqui sai do computador,
fora a vaga e o CV que vão para o LLM; os contatos nunca vão."""

import threading
from collections.abc import Callable, Iterator
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from night_shift.adapters.storage.contacts import ContactsRepository, InterviewRepository
from night_shift.adapters.storage.models import Job
from night_shift.adapters.storage.repository import to_posting
from night_shift.application.interview import InterviewPrep
from night_shift.domain.connections import parse_connections
from night_shift.domain.job import JobPosting
from night_shift.ports import LLMUnavailable
from night_shift.web.api import UtcTime, from_app

# (vaga, o que a empresa diz de si) → material
Interviewer = Callable[[JobPosting, str | None], InterviewPrep]


class Interview(BaseModel):
    title: str
    company: str
    url: str
    prep: InterviewPrep | None
    created_at: UtcTime | None
    working: bool  # a IA está escrevendo agora
    can_write: bool


class ContactRow(BaseModel):
    id: int
    name: str
    company: str
    position: str | None
    url: str | None
    connected_on: date | None


class Contacts(BaseModel):
    total: int  # quantos você importou, no total
    items: list[ContactRow]


class ImportIn(BaseModel):
    csv: str = Field(max_length=10_000_000)


class Imported(BaseModel):
    total: int


def build_interview_api(
    sessions: sessionmaker[Session], interviewer: Interviewer | None = None
) -> APIRouter:
    api = APIRouter(prefix="/api", tags=["entrevistas"])
    write = [Depends(from_app)]
    working: set[int] = set()
    lock = threading.Lock()

    def session() -> Iterator[Session]:
        with sessions.begin() as s:
            yield s

    # scope="function": grava antes de responder (ver web/api.py).
    Db = Annotated[Session, Depends(session, scope="function")]

    def existing(s: Session, job_id: int) -> Job:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "vaga não encontrada")
        return job

    def interview(s: Session, job_id: int) -> Interview:
        job, row = existing(s, job_id), InterviewRepository(s).get(job_id)
        return Interview(
            title=job.title,
            company=job.company_name,
            url=job.url,
            prep=InterviewPrep.model_validate(row.content) if row else None,
            created_at=row.created_at if row else None,
            working=job_id in working,
            can_write=interviewer is not None and bool(job.description.strip()),
        )

    @api.get("/jobs/{job_id}/interview")
    def get(s: Db, job_id: int) -> Interview:
        return interview(s, job_id)

    @api.post("/jobs/{job_id}/interview", dependencies=write)
    def write_prep(job_id: int) -> Interview:
        """Pode demorar, então o banco não fica aberto enquanto a IA escreve."""
        if interviewer is None:
            raise HTTPException(404, "a IA não está disponível neste painel")
        with sessions() as s:
            job = existing(s, job_id)
            if not job.description.strip():
                raise HTTPException(409, "esta vaga não tem descrição para preparar a entrevista")
            posting, about = to_posting(job), job.company.about if job.company else None
        with lock:
            if job_id in working:
                raise HTTPException(409, "o material desta vaga já está sendo escrito")
            working.add(job_id)
        try:
            prep = interviewer(posting, about)
        except LLMUnavailable as e:
            raise HTTPException(503, str(e)) from e
        except Exception as e:
            raise HTTPException(502, str(e) or "a IA falhou") from e
        finally:
            working.discard(job_id)
        with sessions.begin() as s:
            InterviewRepository(s).save(job_id, prep.model_dump())
            return interview(s, job_id)

    @api.get("/contacts")
    def contacts(s: Db, company: Annotated[str, Query(max_length=200)] = "") -> Contacts:
        repo = ContactsRepository(s)
        return Contacts(
            total=repo.count(),
            items=[ContactRow.model_validate(c, from_attributes=True) for c in repo.at(company)],
        )

    @api.post("/contacts", dependencies=write)
    def import_contacts(s: Db, body: ImportIn) -> Imported:
        try:
            connections = parse_connections(body.csv)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        return Imported(total=ContactsRepository(s).replace(connections))

    @api.post("/contacts/clear", dependencies=write)
    def clear(s: Db) -> Imported:
        ContactsRepository(s).clear()
        return Imported(total=0)

    return api
