"""API da extensão do Chrome (``/api/extension``, pasta ``extension/``).

A extensão lê os rótulos do formulário aberto no seu navegador e pergunta aqui o que escrever;
as regras (campo pessoal, aceite, dúvida) são as mesmas da Cola e do preenchimento assistido.
Só a nossa extensão é atendida: o navegador manda a origem dela, que uma página não falsifica.
"""

import base64
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from night_shift.adapters.storage.answers import AnswersRepository
from night_shift.adapters.storage.models import Job
from night_shift.adapters.storage.review import ReviewRepository
from night_shift.application.form_guide import PersonalQuestion, UnknownTopic, save_answer
from night_shift.domain.answers import question_key
from night_shift.domain.candidate import Candidate
from night_shift.domain.enums import ApplicationStatus
from night_shift.domain.form_fields import Field as FormField
from night_shift.domain.form_fields import classify, is_confirmation, normalize_label
from night_shift.domain.job_urls import job_ids

# Sai da chave pública em extension/manifest.json ("key"): é a mesma em qualquer PC.
EXTENSION_ID = "dllgelfbkgflmfhkciedfggbfkmpcied"
ORIGIN = f"chrome-extension://{EXTENSION_ID}"

Label = Annotated[str, StringConstraints(max_length=1000)]
Ref = Annotated[str, StringConstraints(max_length=40)]


class Where(BaseModel):
    url: str = Field(max_length=4000)
    job_id: int | None = None
    text: str = Field("", max_length=20_000)


class FoundJob(BaseModel):
    id: int
    title: str
    company: str


class Found(BaseModel):
    job: FoundJob | None
    sent: bool = False
    looks_sent: bool = False


class PageField(BaseModel):
    ref: Ref
    kind: Literal["text", "select", "combo", "choice", "consent", "file"]
    label: Label
    hint: Label = ""
    options: list[Label] | None = Field(None, max_length=1000)


class ResolveIn(BaseModel):
    job_id: int | None = None
    fields: list[PageField] = Field(max_length=300)


class Answer(BaseModel):
    ref: str
    value: str | None = None
    sensitive: bool = False
    resume: bool = False


class Resolved(BaseModel):
    answers: list[Answer]


class ForJob(BaseModel):
    job_id: int | None = None


class CvFile(BaseModel):
    name: str
    base64: str


class Learned(BaseModel):
    label: Label
    value: Annotated[str, StringConstraints(max_length=2000)]


class LearnIn(ForJob):
    answers: list[Learned] = Field(max_length=100)


class Message(BaseModel):
    message: str


def _from_extension(request: Request) -> None:
    if request.headers.get("Origin") != ORIGIN:
        raise HTTPException(403, "só a extensão do night-shift usa esta API")


def resolve_fields(cand: Candidate, fields: list[PageField]) -> list[Answer]:
    has_last = any(
        classify(f.label, [], False).field is FormField.LAST_NAME
        for f in fields
        if f.kind == "text"
    )
    resume = _resume_field(fields)
    out = []
    for f in fields:
        if f.kind == "file":
            out.append(Answer(ref=f.ref, resume=f is resume))
        elif f.kind == "consent":
            out.append(Answer(ref=f.ref, sensitive=True))
        else:
            r = cand.resolve(f.label, f.options, has_last_name=has_last)
            out.append(Answer(ref=f.ref, value=r.value, sensitive=r.sensitive))
    return out


def _resume_field(fields: list[PageField]) -> PageField | None:
    """O campo do currículo; se nenhum se identifica, o único upload do formulário."""
    files = [f for f in fields if f.kind == "file"]
    kinds = [classify(f.hint or f.label, [], False) for f in files]
    for f, c in zip(files, kinds, strict=True):
        if c.field is FormField.RESUME:
            return f
    alone = len(files) == 1 and kinds[0].field is None and not kinds[0].sensitive
    return files[0] if alone else None


def build_extension_api(
    sessions: sessionmaker[Session],
    auto_threshold: int,
    make_candidate: Callable[[dict[str, str], Job | None], Candidate],
    cv_dir: Path | None,
) -> APIRouter:
    api = APIRouter(
        prefix="/api/extension", tags=["extensão"], dependencies=[Depends(_from_extension)]
    )

    def candidate(s: Session, job_id: int | None) -> Candidate:
        job = s.get(Job, job_id) if job_id is not None else None
        return make_candidate(AnswersRepository(s).bank(), job)

    def find(s: Session, where: Where) -> Job | None:
        ids = job_ids(where.url)
        if ids:
            # O mesmo número pode existir em duas fontes: só vale se der uma vaga.
            jobs = s.scalars(select(Job).where(Job.external_id.in_(ids))).all()
            if len(jobs) == 1:
                return jobs[0]
            if jobs:
                return None
        # A aba já era desta vaga e o endereço mudou no caminho da candidatura.
        return s.get(Job, where.job_id) if where.job_id is not None else None

    @api.post("/job")
    def job(where: Where) -> Found:
        with sessions() as s:
            j = find(s, where)
            if j is None:
                return Found(job=None)
            status = j.application.status if j.application else None
            sent = status not in (None, ApplicationStatus.QUEUED, ApplicationStatus.DISCARDED)
            return Found(
                job=FoundJob(id=j.id, title=j.title, company=j.company_name),
                sent=sent,
                looks_sent=not sent and is_confirmation(where.text),
            )

    @api.post("/resolve")
    def resolve(body: ResolveIn) -> Resolved:
        with sessions() as s:
            return Resolved(answers=resolve_fields(candidate(s, body.job_id), body.fields))

    @api.post("/cv")
    def cv(body: ForJob) -> CvFile:
        with sessions() as s:
            pdf = candidate(s, body.job_id).resume_pdf.resolve()
        if cv_dir is None or not pdf.is_relative_to(cv_dir.resolve()) or not pdf.exists():
            raise HTTPException(404, "CV não encontrado. Gere com: night-shift cv pdf")
        return CvFile(name=pdf.name, base64=base64.b64encode(pdf.read_bytes()).decode())

    @api.post("/learn")
    def learn(body: LearnIn) -> Message:
        """Guarda o que você respondeu à mão. Pergunta pessoal é recusada aqui também."""
        saved = 0
        with sessions.begin() as s:
            job = s.get(Job, body.job_id) if body.job_id is not None else None
            store = AnswersRepository(s)
            for a in body.answers:
                c = classify(a.label, [], False, job.company_name if job else None)
                if c.sensitive or c.field or not a.value.strip():
                    continue
                key = question_key(normalize_label(a.label))
                try:
                    save_answer(store, key, a.value, a.label, c.topic.key if c.topic else "")
                except (PersonalQuestion, UnknownTopic, ValueError):
                    continue
                saved += 1
        many = "s" if saved != 1 else ""
        return Message(message=f"{saved} resposta{many} guardada{many}.")

    @api.post("/sent")
    def sent(body: ForJob) -> Message:
        with sessions.begin() as s:
            j = s.get(Job, body.job_id) if body.job_id is not None else None
            if j is None:
                raise HTTPException(404, "vaga não encontrada")
            # Clicar duas vezes não pode apagar uma resposta ou entrevista já registrada.
            status = j.application.status if j.application else ApplicationStatus.QUEUED
            if status in (ApplicationStatus.QUEUED, ApplicationStatus.DISCARDED):
                ReviewRepository(s, auto_threshold).decide(j.id, ApplicationStatus.APPLIED_MANUAL)
        return Message(message="Marcada como enviada.")

    return api
