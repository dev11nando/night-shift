"""API do que é do sistema todo: avisos do menu, mercado, agendamento e desligar."""

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from night_shift.adapters.storage.funnel import FunnelRepository
from night_shift.adapters.storage.outreach import OutreachRepository
from night_shift.adapters.storage.review import ReviewRepository
from night_shift.domain.enums import Contract, Level
from night_shift.web.api import from_app


class Pending(BaseModel):
    """O que espera por você em cada tela."""

    applications: int  # próxima ação vencendo ou sem resposta há uma semana
    messages: int  # e-mails prontos para enviar


class Bucket(BaseModel):
    level: Level | None
    contract: Contract | None
    count: int
    median_min: int | None
    median_max: int | None


class SalaryJob(BaseModel):
    id: int
    title: str
    company: str
    url: str
    level: Level | None
    contract: Contract | None
    salary_min: int | None
    salary_max: int | None


class Market(BaseModel):
    buckets: list[Bucket]
    jobs: list[SalaryJob]


class System(BaseModel):
    schedule: str | None
    can_turn_off: bool


class TurnedOff(BaseModel):
    report: list[str]


def build_system_api(
    sessions: sessionmaker[Session],
    *,
    schedule_status: Callable[[], str] | None = None,
    on_turn_off: Callable[[], list[str]] | None = None,
) -> APIRouter:
    api = APIRouter(prefix="/api", tags=["sistema"])

    def session() -> Iterator[Session]:
        with sessions() as s:
            yield s

    Db = Annotated[Session, Depends(session)]

    @api.get("/pending")
    def pending(s: Db) -> Pending:
        return Pending(
            applications=FunnelRepository(s).needing_you(),
            messages=OutreachRepository(s).drafts_with_email(),
        )

    @api.get("/market")
    def market(s: Db) -> Market:
        repo = ReviewRepository(s)
        return Market(
            buckets=[Bucket(**vars(b)) for b in repo.salary_buckets()],
            jobs=[
                SalaryJob(
                    id=j.id,
                    title=j.title,
                    company=j.company_name,
                    url=j.url,
                    level=j.level,
                    contract=j.contract,
                    salary_min=j.salary_min,
                    salary_max=j.salary_max,
                )
                for j in repo.jobs_with_salary()
            ],
        )

    @api.get("/system")
    def system() -> System:
        return System(
            schedule=schedule_status() if schedule_status else None,
            can_turn_off=on_turn_off is not None,
        )

    @api.post("/system/off", dependencies=[Depends(from_app)])
    def turn_off() -> TurnedOff:
        if on_turn_off is None:
            raise HTTPException(404, "não dá para desligar por aqui neste sistema")
        return TurnedOff(report=on_turn_off())

    return api
