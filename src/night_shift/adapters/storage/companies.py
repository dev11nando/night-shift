"""Tudo o que o sistema sabe de uma empresa: vagas, candidaturas e mensagens."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from night_shift.adapters.storage.models import Company, Job, Outreach, Score
from night_shift.domain.enums import ApplicationStatus
from night_shift.domain.text import fold

NOT_APPLIED = (ApplicationStatus.QUEUED, ApplicationStatus.DISCARDED)


@dataclass(frozen=True)
class CompanySummary:
    company: Company
    open_jobs: int  # abertas que passaram no filtro
    applications: int
    messages: int


class CompaniesRepository:
    def __init__(self, session: Session) -> None:
        self.s = session

    def _relevant_jobs(self):
        """Vagas que passaram no filtro ou que você já decidiu (as cortadas só fazem volume)."""
        return (
            select(Job)
            .join(Score, Score.job_id == Job.id)
            .options(joinedload(Job.score), joinedload(Job.application))
            .where(or_(Score.filter_reason.is_(None), Job.application.has()))
        )

    def summaries(self, search: str = "") -> list[CompanySummary]:
        """Empresas da sua lista; primeiro as que têm candidatura, depois mais vagas abertas."""
        open_jobs: Counter[int] = Counter()
        applied: Counter[int] = Counter()
        for job in self.s.scalars(self._relevant_jobs().where(Job.company_id.is_not(None))):
            open_jobs[job.company_id] += job.closed_at is None and job.score.filter_reason is None
            applied[job.company_id] += (
                job.application is not None and job.application.status not in NOT_APPLIED
            )
        messages = Counter(self.s.scalars(select(Outreach.company_id)))
        terms = fold(search).split()
        rows = [
            CompanySummary(c, open_jobs[c.id], applied[c.id], messages[c.id])
            for c in self.s.scalars(select(Company))
            if all(t in fold(f"{c.name} {c.sector or ''}") for t in terms)
        ]
        rows.sort(key=lambda r: (-r.applications, -r.open_jobs, fold(r.company.name)))
        return rows

    def jobs(self, company_id: int) -> Sequence[Job]:
        """Abertas primeiro, da maior nota para a menor."""
        q = self._relevant_jobs().where(Job.company_id == company_id)
        return self.s.scalars(
            q.order_by(Job.closed_at.is_not(None), Score.llm_score.desc().nulls_last(), Job.title)
        ).all()

    def messages(self, company_id: int) -> Sequence[Outreach]:
        return self.s.scalars(
            select(Outreach)
            .where(Outreach.company_id == company_id)
            .order_by(Outreach.created_at.desc())
        ).all()
