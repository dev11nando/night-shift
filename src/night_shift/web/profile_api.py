"""API do Meu perfil (respostas, preferências, CVs) e do Motor (buscas)."""

import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from night_shift.adapters.profile_file import save_preferences
from night_shift.adapters.storage.answers import AnswersRepository
from night_shift.adapters.storage.models import Job, Run
from night_shift.adapters.storage.repository import JobRepository, to_posting
from night_shift.adapters.storage.review import ReviewRepository
from night_shift.config import ConfigError, Preferences, SalaryTarget, load_profile
from night_shift.domain.answers import TOPICS, Kind
from night_shift.domain.candidate import Candidate
from night_shift.domain.enums import Contract, Level, WorkModel
from night_shift.domain.filters import HardFilter
from night_shift.domain.naming import find_stable_cv
from night_shift.domain.text import fold
from night_shift.web.api import FRESH, JobRow, UtcTime, from_app, job_row
from night_shift.web.live import COUNTERS, live_context

STACKS = ("python", "ia", "java")
LANGS = ("pt", "en")
HISTORY = 20

Term = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Terms = Annotated[list[Term], Field(max_length=100)]


class Option(BaseModel):
    value: str
    label: str


class TopicRow(BaseModel):
    key: str
    label: str
    help: str
    options: list[Option] | None
    value: str
    known: str  # o que já vem do CV ou do perfil, se você não responder


class SpecificRow(BaseModel):
    key: str
    label: str
    value: str


class Answers(BaseModel):
    topics: list[TopicRow]
    specific: list[SpecificRow]


class PreferencesIn(BaseModel):
    levels: list[Level] = Field(min_length=1)
    work_models: list[WorkModel] = Field(min_length=1)
    contracts: list[Contract] = Field(min_length=1)
    locations: Terms
    salary: dict[Level, SalaryTarget]
    title_keywords: Terms = Field(min_length=1)
    keywords: Terms
    blocked_keywords: Terms
    stack_levels: dict[Literal["python", "ia", "java"], list[Level]]
    gupy_search_terms: Terms


class CvFile(BaseModel):
    stack: str
    lang: str
    name: str | None  # None: o PDF ainda não foi gerado
    editable: bool


class ProfileOut(BaseModel):
    name: str
    preferences: Preferences
    cvs: list[CvFile]


class Saved(BaseModel):
    preferences: Preferences
    back: int  # vagas cortadas que agora passam
    cut: int  # vagas sem decisão que agora são cortadas


class StageState(BaseModel):
    label: str
    state: Literal["done", "active", "todo"]


class RunRow(BaseModel):
    id: int
    started_at: UtcTime
    finished_at: UtcTime | None
    status: str
    counters: dict[str, int]
    errors: list[str]


class Engine(BaseModel):
    running: bool
    item: str | None
    stages: list[StageState]
    elapsed: str | None
    remaining: str | None
    log: list[str]
    recent: list[JobRow]
    history: list[RunRow]


def _clean(terms: list[str]) -> list[str]:
    """Sem vazios nem repetidos, na ordem em que você escreveu."""
    return list({fold(t): t for t in reversed(terms) if t}.values())[::-1]


def _options(topic) -> list[Option] | None:
    if topic.kind is Kind.YES_NO:
        return [Option(value="sim", label="Sim"), Option(value="nao", label="Não")]
    if topic.kind is Kind.CHOICE:
        return [Option(value=c, label=c) for c in topic.choices]
    return None


def build_profile_api(
    sessions: sessionmaker[Session],
    *,
    profile_file: Path | None = None,
    cv_dir: Path | None = None,
    logs_dir: Path | None = None,
    cv_source: Callable[[str, str], Path] | None = None,
    make_candidate: Callable[[dict[str, str], Job | None], Candidate] | None = None,
) -> APIRouter:
    api = APIRouter(prefix="/api", tags=["perfil"])

    def session() -> Iterator[Session]:
        with sessions.begin() as s:
            yield s

    # scope="function": grava antes de responder (ver web/api.py).
    Db = Annotated[Session, Depends(session, scope="function")]

    def current_profile():
        if profile_file is None:
            raise HTTPException(404, "perfil indisponível")
        try:
            return load_profile(profile_file)
        except ConfigError as e:
            raise HTTPException(500, f"o profile.yaml tem um erro: {e}") from e

    # ------------------------------------------------------------ respostas

    @api.get("/answers")
    def answers(s: Db) -> Answers:
        repo = AnswersRepository(s)
        saved = repo.bank()
        try:
            known = make_candidate({}, None).bank if make_candidate else {}
        except ConfigError as e:
            raise HTTPException(500, str(e)) from e
        return Answers(
            topics=[
                TopicRow(
                    key=t.key,
                    label=t.label,
                    help=t.help,
                    options=_options(t),
                    value=saved.get(t.key, ""),
                    known=known.get(t.key, ""),
                )
                for t in TOPICS
            ],
            specific=[
                SpecificRow(key=a.key, label=a.label, value=a.value) for a in repo.specific()
            ],
        )

    # ---------------------------------------------------------- preferências

    @api.get("/profile")
    def profile() -> ProfileOut:
        prof = current_profile()
        cvs = []
        for stack in STACKS if cv_dir else ():
            for lang in LANGS:
                name = find_stable_cv(cv_dir, prof.short_name, stack, lang)
                editable = cv_source is not None and cv_source(stack, lang).is_file()
                if name or editable:
                    cvs.append(CvFile(stack=stack, lang=lang, name=name, editable=editable))
        return ProfileOut(name=prof.name, preferences=prof.preferences, cvs=cvs)

    @api.get("/profile/cv/{name}")
    def cv(name: str) -> FileResponse:
        if cv_dir is None or not re.fullmatch(r"[\w-]+\.pdf", name):
            raise HTTPException(404)
        file = cv_dir / name
        if not file.is_file():
            raise HTTPException(404, "CV não encontrado")
        return FileResponse(
            file,
            media_type="application/pdf",
            content_disposition_type="inline",
            headers=FRESH,
        )

    @api.post("/profile/preferences", dependencies=[Depends(from_app)])
    def preferences(s: Db, body: PreferencesIn) -> Saved:
        """Grava no profile.yaml e já passa o filtro de novo nas vagas sem decisão."""
        before = current_profile().preferences
        data = body.model_dump()
        for key in (
            "locations",
            "title_keywords",
            "keywords",
            "blocked_keywords",
            "gupy_search_terms",
        ):
            data[key] = _clean(data[key])
        if not data["title_keywords"]:
            raise HTTPException(422, "diga ao menos uma palavra que o título precisa ter")
        # Um tipo de CV que a tela não conhece continua como estava.
        data["stack_levels"] = {**before.stack_levels, **data["stack_levels"]}
        new = Preferences.model_validate(data)
        evaluate = HardFilter(new).evaluate
        back, cut = JobRepository(s).refilter(lambda job: evaluate(to_posting(job)).reason)
        try:
            # Por último: se o arquivo não gravar, o filtro também não muda.
            saved = save_preferences(profile_file, new).preferences
        except (ConfigError, OSError) as e:
            raise HTTPException(500, f"não salvei: {e}") from e
        return Saved(preferences=saved, back=back, cut=cut)

    # ----------------------------------------------------------------- motor

    @api.get("/engine")
    def engine(s: Db) -> Engine:
        ctx = live_context(ReviewRepository(s), logs_dir)
        run: Run | None = ctx["run"]
        runs = s.scalars(select(Run).order_by(Run.id.desc()).limit(HISTORY))
        return Engine(
            running=ctx["running"],
            item=run.current_item if run else None,
            stages=[StageState(**st) for st in ctx.get("stages", [])],
            elapsed=ctx.get("elapsed"),
            remaining=ctx.get("remaining"),
            log=ctx.get("log_lines", []),
            recent=[JobRow(**job_row(sc)) for sc in ctx.get("recent", [])],
            history=[
                RunRow(
                    id=r.id,
                    started_at=r.started_at,
                    finished_at=r.finished_at,
                    status=r.status,
                    counters={
                        label: n for key, label in COUNTERS if (n := (r.stats or {}).get(key, 0))
                    },
                    errors=r.errors or [],
                )
                for r in runs
            ],
        )

    return api
