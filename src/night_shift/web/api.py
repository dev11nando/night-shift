"""API JSON da Mesa (``/api``). Só leitura e decisão: nada daqui envia candidatura."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, PlainSerializer
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session, sessionmaker

from night_shift.adapters.questions import Question
from night_shift.adapters.storage.answers import AnswersRepository
from night_shift.adapters.storage.models import Application, Job, Score
from night_shift.adapters.storage.review import APPLIED, ReviewRepository
from night_shift.application.form_guide import (
    Kind,
    PersonalQuestion,
    UnknownTopic,
    guide_rows,
    save_answer,
)
from night_shift.domain.candidate import Candidate
from night_shift.domain.enums import ApplicationStatus, Source
from night_shift.ports import SourceError
from night_shift.web.live import live_context

MAX_SNOOZE = timedelta(days=90)


def _iso(value: datetime) -> str:
    """O SQLite devolve sem fuso; sem o "+00:00" o navegador leria como hora local."""
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


UtcTime = Annotated[datetime, PlainSerializer(_iso)]
View = Literal["fila", "conferir", "adiadas", "aplicadas", "descartadas", "fechadas"]


# O nome do PDF não muda quando você edita o CV: sem isto o navegador pode usar o antigo.
FRESH = {"Cache-Control": "no-cache"}


class JobRow(BaseModel):
    id: int
    title: str
    company: str
    source: str
    stack: str | None
    level: str | None
    work_model: str | None
    contract: str | None
    location: str | None
    salary_min: int | None
    salary_max: int | None
    score: int | None
    alerts: int
    status: str
    snoozed_until: UtcTime | None
    closed: bool


class AssistedApply(BaseModel):
    """Como foi o preenchimento feito por ``night-shift apply``."""

    sent: bool
    filled: int
    resume_attached: bool
    unanswered: int  # obrigatórias que ficaram para você
    captcha: str | None
    shots: list[Literal["preenchido", "confirmado"]]


class JobDetail(JobRow):
    company_id: int | None
    url: str
    rationale: str | None
    red_flags: list[str]
    description: str
    letter: str | None
    letter_subject: str | None
    apply: AssistedApply | None
    cv_name: str | None
    has_form: bool
    applied_at: UtcTime | None


class Counts(BaseModel):
    fila: int
    conferir: int
    adiadas: int
    aplicadas: int
    descartadas: int
    fechadas: int
    awaiting_score: int


class Desk(BaseModel):
    jobs: list[JobRow]
    counts: Counts


class Decision(BaseModel):
    action: Literal["applied", "discard", "snooze", "undo"]
    until: datetime | None = None


class FormRow(BaseModel):
    label: str
    required: bool
    kind: Kind
    value: str | None
    options: list[str] | None
    key: str
    topic: str | None


class AnswerIn(BaseModel):
    key: str = Field(max_length=200)
    value: str = Field(max_length=2000)
    label: str = Field("", max_length=500)
    topic: str = Field("", max_length=50)


class RunState(BaseModel):
    id: int | None
    running: bool
    stage: str | None
    item: str | None
    status: str | None
    counters: dict[str, int]
    errors: list[str]
    finished_at: UtcTime | None
    can_start: bool
    can_stop: bool
    awaiting_score: int


class Message(BaseModel):
    message: str


def job_row(sc: Score) -> dict:
    j = sc.job
    return {
        "id": j.id,
        "title": j.title,
        "company": j.company_name,
        "source": j.source,
        "stack": j.stack,
        "level": j.level,
        "work_model": j.work_model,
        "contract": j.contract,
        "location": j.location,
        "salary_min": j.salary_min,
        "salary_max": j.salary_max,
        "score": sc.llm_score,
        "alerts": len(sc.red_flags or []),
        "status": j.application.status if j.application else ApplicationStatus.QUEUED,
        "snoozed_until": j.snoozed_until,
        "closed": j.closed_at is not None,
    }


SHOTS = {"preenchido": "filled_shot", "confirmado": "confirmed_shot"}


def assisted(app: Application | None) -> AssistedApply | None:
    data = ((app.answers or {}) if app else {}).get("apply")
    if not data:
        return None
    return AssistedApply(
        sent=app.status is ApplicationStatus.AUTO_APPLIED,
        filled=len(data.get("filled") or []),
        resume_attached=bool(data.get("resume_attached")),
        unanswered=len(data.get("unanswered_required") or []),
        captcha=data.get("captcha") or None,
        shots=[kind for kind, key in SHOTS.items() if data.get(key)],
    )


def from_app(request: Request) -> None:
    """Escrita só com o header do front: outro site não consegue mandá-lo sem CORS, que esta
    API não libera."""
    if request.headers.get("X-Night-Shift") != "1":
        raise HTTPException(403, "use a Mesa")


def build_api(
    sessions: sessionmaker[Session],
    auto_threshold: int,
    *,
    cv_dir: Path | None = None,
    shots_dir: Path | None = None,
    logs_dir: Path | None = None,
    start_run: Callable[[], str] | None = None,
    request_stop: Callable[[], None] | None = None,
    make_candidate: Callable[[dict[str, str], Job | None], Candidate] | None = None,
    form_questions: Callable[[str, str], list[Question]] | None = None,
) -> APIRouter:
    api = APIRouter(prefix="/api", tags=["mesa"])
    write = [Depends(from_app)]

    def repo() -> Iterator[ReviewRepository]:
        with sessions.begin() as s:
            yield ReviewRepository(s, auto_threshold)

    # scope="function": grava antes de responder. No padrão, a resposta sai primeiro e a tela
    # relê dados velhos (ou acha que salvou quando a gravação falhou).
    Repo = Annotated[ReviewRepository, Depends(repo, scope="function")]

    def counts(r: ReviewRepository) -> Counts:
        c = r.counts()
        return Counts(
            fila=c.queued,
            conferir=c.links,
            adiadas=len(r.snoozed()),
            aplicadas=c.applied,
            descartadas=c.discarded,
            fechadas=c.closed,
            awaiting_score=r.awaiting_score(),
        )

    def cv_path(r: ReviewRepository, job: Job) -> Path | None:
        """CV fixo do tipo da vaga, só se existir dentro da pasta de CVs."""
        if make_candidate is None or cv_dir is None:
            return None
        pdf = make_candidate(AnswersRepository(r.s).bank(), job).resume_pdf.resolve()
        return pdf if pdf.is_relative_to(cv_dir.resolve()) and pdf.exists() else None

    def has_form(job: Job) -> bool:
        return bool(
            job.source is Source.GREENHOUSE
            and job.company
            and job.company.ats_slug
            and make_candidate
            and form_questions
        )

    def get_job(r: ReviewRepository, job_id: int) -> Job:
        job = r.s.get(Job, job_id)
        if job is None or job.score is None:
            raise HTTPException(404, "vaga não encontrada")
        return job

    @api.get("/desk")
    def desk(
        r: Repo,
        view: View = "fila",
        q: Annotated[str, Query(max_length=100)] = "",
        stack: Literal["", "python", "ia", "java"] = "",
        order: Literal["nota", "recentes", "empresa"] = "nota",
    ) -> Desk:
        if view == "fila":
            scores = r.queue(limit=500, stack=stack or None, search=q, order=order)
        elif view == "conferir":
            scores = r.links(q)
        elif view == "adiadas":
            scores = r.snoozed()
        elif view == "fechadas":
            scores = r.closed()
        else:
            applied = view == "aplicadas"
            scores = r.decided(APPLIED if applied else (ApplicationStatus.DISCARDED,))
        return Desk(jobs=[JobRow(**job_row(sc)) for sc in scores], counts=counts(r))

    @api.get("/jobs/{job_id}")
    def detail(r: Repo, job_id: int) -> JobDetail:
        job = get_job(r, job_id)
        pdf = cv_path(r, job)
        app = job.application
        return JobDetail(
            **job_row(job.score),
            company_id=job.company_id,
            url=job.url,
            rationale=job.score.rationale,
            red_flags=job.score.red_flags or [],
            description=job.description,
            letter=app.cover_letter if app else None,
            letter_subject=(app.answers or {}).get("letter_subject") if app else None,
            apply=assisted(app),
            cv_name=pdf.name if pdf else None,
            has_form=has_form(job),
            applied_at=app.applied_at if app else None,
        )

    @api.get("/jobs/{job_id}/cv")
    def cv(r: Repo, job_id: int) -> FileResponse:
        pdf = cv_path(r, get_job(r, job_id))
        if pdf is None:
            raise HTTPException(404, "CV não encontrado")
        return FileResponse(
            pdf,
            media_type="application/pdf",
            filename=pdf.name,
            content_disposition_type="inline",
            headers=FRESH,
        )

    @api.get("/jobs/{job_id}/shot/{kind}")
    def shot(r: Repo, job_id: int, kind: Literal["preenchido", "confirmado"]) -> FileResponse:
        app = get_job(r, job_id).application
        path = (((app.answers or {}) if app else {}).get("apply") or {}).get(SHOTS[kind])
        png = Path(path).resolve() if path else None
        # Só serve arquivo de dentro da pasta de prints, mesmo que o banco tenha outro caminho.
        if (
            png is None
            or shots_dir is None
            or not png.is_relative_to(shots_dir.resolve())
            or not png.is_file()
        ):
            raise HTTPException(404, "print não encontrado")
        return FileResponse(png, media_type="image/png")

    @api.get("/jobs/{job_id}/form")
    def form(job_id: int) -> list[FormRow]:
        """Perguntas do formulário com a sua resposta para cada uma."""
        with sessions() as s:
            job = s.get(Job, job_id)
            if job is None or not has_form(job):
                raise HTTPException(404, "esta vaga não tem perguntas para mostrar")
            slug, external_id = job.company.ats_slug, job.external_id
            cand = make_candidate(AnswersRepository(s).bank(), job)
        # Fora da sessão: a rede pode demorar e não deve segurar o banco.
        try:
            questions = form_questions(slug, external_id)
        except SourceError as e:
            raise HTTPException(502, f"não consegui ler o formulário agora: {e}") from e
        return [
            FormRow(
                label=row.q.label,
                required=row.q.required,
                kind=row.kind,
                value=row.value,
                options=row.q.options,
                key=row.key,
                topic=row.topic,
            )
            for row in guide_rows(cand, questions)
        ]

    @api.post("/jobs/{job_id}/decision", dependencies=write)
    def decide(r: Repo, job_id: int, body: Decision) -> Counts:
        try:
            if body.action == "undo":
                r.undo(job_id)
            elif body.action == "snooze":
                now = datetime.now(UTC)
                if body.until is None or body.until.tzinfo is None:
                    raise HTTPException(422, "diga até quando adiar, com fuso")
                if not now < body.until <= now + MAX_SNOOZE:
                    raise HTTPException(422, "adie para uma data futura, até 90 dias")
                r.snooze(job_id, body.until)
            else:
                applied = body.action == "applied"
                r.decide(
                    job_id,
                    ApplicationStatus.APPLIED_MANUAL if applied else ApplicationStatus.DISCARDED,
                )
        except NoResultFound as e:
            raise HTTPException(404, "vaga não encontrada") from e
        return counts(r)

    @api.post("/answers", dependencies=write)
    def answer(r: Repo, body: AnswerIn) -> Message:
        try:
            name, clean = save_answer(
                AnswersRepository(r.s), body.key, body.value, body.label, body.topic
            )
        except UnknownTopic as e:
            raise HTTPException(404, "assunto desconhecido") from e
        except PersonalQuestion as e:
            raise HTTPException(422, "pergunta pessoal não é guardada") from e
        except ValueError as e:
            raise HTTPException(422, f"não salvei: {e}") from e
        return Message(message=f"{'Salva' if clean else 'Apagada'}: {name}")

    @api.get("/run")
    def run_state(r: Repo) -> RunState:
        ctx = live_context(r, logs_dir)
        run = ctx["run"]
        return RunState(
            id=run.id if run else None,
            running=ctx["running"],
            stage=next((s["label"] for s in ctx.get("stages", []) if s["state"] == "active"), None),
            item=run.current_item if run else None,
            status=run.status if run else None,
            counters=dict(ctx.get("counters", [])),
            errors=(run.errors or []) if run else [],
            finished_at=run.finished_at if run else None,
            can_start=start_run is not None,
            can_stop=request_stop is not None,
            awaiting_score=r.awaiting_score(),
        )

    @api.post("/run/start", dependencies=write)
    def run_start() -> Message:
        if start_run is None:
            raise HTTPException(404, "busca indisponível neste sistema")
        return Message(message=start_run())

    @api.post("/run/stop", dependencies=write)
    def run_stop() -> Message:
        if request_stop is None:
            raise HTTPException(404)
        request_stop()
        return Message(message="Parada pedida: termina a vaga atual e encerra.")

    return api
