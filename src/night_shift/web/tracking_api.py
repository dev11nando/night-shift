"""API do quadro de candidaturas e das empresas (``/api/board``, ``/api/companies``)."""

from collections.abc import Iterator
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session, sessionmaker

from night_shift.adapters.storage.companies import CompaniesRepository
from night_shift.adapters.storage.funnel import REJECTED, STAGES, FunnelRepository
from night_shift.adapters.storage.models import Application, Company, utcnow
from night_shift.application.outreach import linkedin_people_search
from night_shift.web.api import JobRow, UtcTime, from_app, job_row

Stage = Literal["aplicadas", "resposta", "entrevista", "proposta", "recusadas"]
# Nome da coluna → nome do movimento no FunnelRepository.
_MOVE = {"aplicadas": "aplicada", "recusadas": "recusada"}
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Card(BaseModel):
    job_id: int
    title: str
    company: str
    applied_at: UtcTime | None
    since: UtcTime
    closed: bool
    notes: int
    next_action: str | None
    next_action_on: date | None


class Column(BaseModel):
    key: Stage
    label: str
    cards: list[Card]


class Step(BaseModel):
    label: str
    reached: int
    rate: int | None  # % que chegou aqui vindo da etapa anterior


class SourceRow(BaseModel):
    source: str
    reached: list[int]  # quantas chegaram a cada etapa, na ordem de ``steps``


class Board(BaseModel):
    columns: list[Column]
    steps: list[Step]
    sources: list[SourceRow]
    messages_sent: int
    messages_replied: int


class Event(BaseModel):
    at: UtcTime
    status: str


class Note(BaseModel):
    id: int
    at: UtcTime
    text: str


class Tracking(BaseModel):
    job_id: int
    title: str
    company: str
    company_id: int | None
    url: str
    closed: bool
    stage: Stage
    applied_at: UtcTime | None
    events: list[Event]
    notes: list[Note]
    next_action: str | None
    next_action_on: date | None


class MoveIn(BaseModel):
    to: Stage


class NoteIn(BaseModel):
    text: Text


class NextIn(BaseModel):
    """Vazio apaga a próxima ação."""

    text: str = Field("", max_length=200)
    on: date | None = None


class CompanyRow(BaseModel):
    id: int
    name: str
    sector: str | None
    open_jobs: int
    applications: int
    messages: int


class CompanyMessage(BaseModel):
    id: int
    subject: str
    status: str
    to: str | None
    created_at: UtcTime
    sent_at: UtcTime | None


class CompanyDetail(BaseModel):
    id: int
    name: str
    sector: str | None
    about: str | None
    website: str | None
    careers_url: str | None
    contact: str | None
    contact_source: str | None
    linkedin_url: str
    jobs: list[JobRow]
    messages: list[CompanyMessage]


def _stage(app: Application) -> Stage | None:
    return next((key for key, _, statuses in [*STAGES, REJECTED] if app.status in statuses), None)


def build_tracking_api(sessions: sessionmaker[Session]) -> APIRouter:
    api = APIRouter(prefix="/api", tags=["candidaturas"])
    write = [Depends(from_app)]

    def session() -> Iterator[Session]:
        with sessions.begin() as s:
            yield s

    # scope="function": grava antes de responder (ver web/api.py).
    Db = Annotated[Session, Depends(session, scope="function")]

    def tracked(s: Session, job_id: int) -> Application:
        app = FunnelRepository(s).application(job_id)
        if app is None or _stage(app) is None:
            raise HTTPException(404, "esta vaga não está nas candidaturas")
        return app

    def tracking(s: Session, app: Application) -> Tracking:
        job = app.job
        return Tracking(
            job_id=job.id,
            title=job.title,
            company=job.company_name,
            company_id=job.company_id,
            url=job.url,
            closed=job.closed_at is not None,
            stage=_stage(app),
            applied_at=app.applied_at,
            events=[Event(at=e.at, status=e.status) for e in app.events],
            notes=[
                Note(id=n.id, at=n.created_at, text=n.text)
                for n in FunnelRepository(s).notes([job.id])[job.id]
            ],
            next_action=app.next_action,
            next_action_on=app.next_action_on,
        )

    @api.get("/board")
    def board(s: Db) -> Board:
        repo = FunnelRepository(s)
        columns = repo.board()
        notes = repo.notes([a.job_id for apps in columns.values() for a in apps])
        total, *by_source = repo.conversions()
        sent, replied = repo.outreach_stats()
        return Board(
            columns=[
                Column(
                    key=key,
                    label=label,
                    cards=[
                        Card(
                            job_id=a.job_id,
                            title=a.job.title,
                            company=a.job.company_name,
                            applied_at=a.applied_at,
                            since=a.events[-1].at if a.events else a.updated_at,
                            closed=a.job.closed_at is not None,
                            notes=len(notes[a.job_id]),
                            next_action=a.next_action,
                            next_action_on=a.next_action_on,
                        )
                        for a in columns[key]
                    ],
                )
                for key, label, _ in [*STAGES, REJECTED]
            ],
            steps=[
                Step(label=label, reached=total.reached[i], rate=total.rate(i - 1) if i else None)
                for i, (_, label, _) in enumerate(STAGES)
            ],
            sources=[SourceRow(source=c.label, reached=c.reached) for c in by_source],
            messages_sent=sent,
            messages_replied=replied,
        )

    @api.get("/jobs/{job_id}/tracking")
    def get_tracking(s: Db, job_id: int) -> Tracking:
        return tracking(s, tracked(s, job_id))

    @api.post("/jobs/{job_id}/stage", dependencies=write)
    def move(s: Db, job_id: int, body: MoveIn) -> Tracking:
        app = tracked(s, job_id)
        # Soltar na mesma coluna não é mudança (nem troca "aplicada pelo night-shift").
        if _stage(app) != body.to:
            app = FunnelRepository(s).move(job_id, _MOVE.get(body.to, body.to))
        return tracking(s, app)

    @api.post("/jobs/{job_id}/stage/undo", dependencies=write)
    def undo_move(s: Db, job_id: int, body: MoveIn) -> Tracking:
        """``to`` é a etapa a que se quer voltar: se o cartão já mudou de novo, recusa."""
        app = tracked(s, job_id)
        previous = app.events[-2].status if len(app.events) > 1 else None
        stage = next((k for k, _, ss in [*STAGES, REJECTED] if previous in ss), None)
        if stage != body.to or not FunnelRepository(s).undo_move(app):
            raise HTTPException(409, "esta candidatura já mudou de novo")
        return tracking(s, app)

    @api.post("/jobs/{job_id}/notes", dependencies=write)
    def add_note(s: Db, job_id: int, body: NoteIn) -> Tracking:
        app = tracked(s, job_id)
        FunnelRepository(s).add_note(job_id, body.text)
        return tracking(s, app)

    @api.post("/jobs/{job_id}/notes/{note_id}/delete", dependencies=write)
    def delete_note(s: Db, job_id: int, note_id: int) -> Tracking:
        app = tracked(s, job_id)
        try:
            FunnelRepository(s).delete_note(job_id, note_id)
        except NoResultFound as e:
            raise HTTPException(404, "anotação não encontrada") from e
        return tracking(s, app)

    @api.post("/jobs/{job_id}/next", dependencies=write)
    def set_next(s: Db, job_id: int, body: NextIn) -> Tracking:
        app = tracked(s, job_id)
        text = body.text.strip()
        app.next_action = text or None
        app.next_action_on = body.on if text else None
        app.updated_at = utcnow()
        s.flush()
        return tracking(s, app)

    @api.get("/companies")
    def companies(s: Db, q: Annotated[str, Query(max_length=100)] = "") -> list[CompanyRow]:
        return [
            CompanyRow(
                id=r.company.id,
                name=r.company.name,
                sector=r.company.sector,
                open_jobs=r.open_jobs,
                applications=r.applications,
                messages=r.messages,
            )
            for r in CompaniesRepository(s).summaries(q)
        ]

    @api.get("/companies/{company_id}")
    def company(s: Db, company_id: int) -> CompanyDetail:
        c = s.get(Company, company_id)
        if c is None:
            raise HTTPException(404, "empresa não encontrada")
        repo = CompaniesRepository(s)
        return CompanyDetail(
            id=c.id,
            name=c.name,
            sector=c.sector,
            about=c.about,
            website=c.website,
            careers_url=c.careers_url,
            contact=c.outreach_contact,
            contact_source=c.contact_source_url,
            linkedin_url=linkedin_people_search(c.name),
            jobs=[JobRow(**job_row(j.score)) for j in repo.jobs(company_id)],
            messages=[
                CompanyMessage(
                    id=m.id,
                    subject=m.subject,
                    status=m.status,
                    to=m.to_address,
                    created_at=m.created_at,
                    sent_at=m.sent_at,
                )
                for m in repo.messages(company_id)
            ],
        )

    return api
