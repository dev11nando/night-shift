from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from night_shift.adapters.storage.models import Application, Company, Job, Run, Score, utcnow
from night_shift.config import CompanyConfig
from night_shift.domain.enrich import enrich
from night_shift.domain.enums import LINK_ONLY, ApplicationStatus, RunStatus, Source
from night_shift.domain.filters import is_filter_reason
from night_shift.domain.job import JobPosting


def to_posting(job: Job) -> JobPosting:
    return JobPosting(
        source=job.source,
        external_id=job.external_id,
        company_name=job.company_name,
        title=job.title,
        description=job.description,
        url=job.url,
        location=job.location,
        work_model=job.work_model,
        contract=job.contract,
        level=job.level,
        stack=job.stack,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        published_at=job.published_at,
    )


class JobRepository:
    def __init__(self, session: Session) -> None:
        self.s = session

    # ---------------------------------------------------------------- companies

    def sync_companies(self, configs: Sequence[CompanyConfig]) -> dict[str, int]:
        """Upsert por nome. Retorna ``{nome: id}``."""
        existing = {c.name: c for c in self.s.scalars(select(Company))}
        for cfg in configs:
            row = existing.get(cfg.name) or Company(name=cfg.name)
            row.sector, row.website = cfg.sector, cfg.website
            row.ats, row.ats_slug = cfg.ats, cfg.slug
            # Contato manual do YAML vence; sem ele, mantém o que o `discover` achou.
            if cfg.outreach_contact:
                row.outreach_contact = cfg.outreach_contact
                row.contact_source_url = "config/companies.yaml"
            self.s.add(row)
            existing[cfg.name] = row
        self.s.flush()
        return {name: c.id for name, c in existing.items()}

    # --------------------------------------------------------------------- jobs

    def add_if_new(self, posting: JobPosting, company_id: int | None) -> bool:
        """Insere a vaga se ainda não existe (mesma fonte+id ou mesmo conteúdo)."""
        dup = self.s.scalar(
            select(
                exists().where(
                    ((Job.source == posting.source) & (Job.external_id == posting.external_id))
                    | (Job.content_hash == posting.content_hash)
                )
            )
        )
        if dup:
            return False
        self.s.add(
            Job(
                source=posting.source,
                external_id=posting.external_id,
                company_id=company_id,
                company_name=posting.company_name,
                title=posting.title,
                description=posting.description,
                location=posting.location,
                work_model=posting.work_model,
                contract=posting.contract,
                level=posting.level,
                stack=posting.stack,
                salary_min=posting.salary_min,
                salary_max=posting.salary_max,
                url=posting.url,
                content_hash=posting.content_hash,
                published_at=posting.published_at,
            )
        )
        return True

    def _in_play(self):
        """Condição: passou no filtro e você ainda não decidiu."""
        decided = select(Application.job_id).where(Application.status != ApplicationStatus.QUEUED)
        passed = select(Score.job_id).where(Score.filter_reason.is_(None))
        return Job.id.in_(passed) & Job.id.not_in(decided)

    def sync_board(self, source: Source, company: str, postings: Sequence[JobPosting]) -> int:
        """Compara as vagas guardadas de um board com a lista completa que ele devolveu agora.

        Fora da lista = fechada; de volta à lista = reaberta. Vaga republicada com outro id
        (mesmo conteúdo) passa a apontar para o anúncio novo. Lista vazia não fecha nada:
        pode ser falha do site. Retorna quantas das que esperavam você fecharam."""
        if not postings:
            return 0
        ids = {p.external_id for p in postings}
        by_hash = {p.content_hash: p for p in postings}
        in_play = set(self.s.scalars(select(Job.id).where(self._in_play())))
        jobs = self.s.scalars(
            select(Job).where(Job.source == source, Job.company_name == company)
        ).all()
        stored = {j.external_id for j in jobs}
        closed = 0
        for job in jobs:
            repost = by_hash.get(job.content_hash)
            if job.external_id not in ids and repost and repost.external_id not in stored:
                stored.add(repost.external_id)
                job.external_id, job.url = repost.external_id, repost.url
            if job.external_id in ids:
                job.closed_at = None
            elif job.closed_at is None:
                job.closed_at = utcnow()
                closed += job.id in in_play
        return closed

    def to_check(self, source: Source, every: timedelta) -> Sequence[Job]:
        """Vagas em jogo dessa fonte que não foram conferidas pelo link há ``every``."""
        return self.s.scalars(
            select(Job)
            .where(
                Job.source == source,
                Job.closed_at.is_(None),
                self._in_play(),
                or_(Job.open_checked_at.is_(None), Job.open_checked_at < utcnow() - every),
            )
            .order_by(Job.id)
        ).all()

    def enrich_existing(self) -> int:
        """Reaplica ``enrich`` em vagas já gravadas (nível, contrato, salário). Retorna quantas
        mudaram. Útil depois de melhorar a extração."""
        changed = 0
        for job in self.s.scalars(select(Job)):
            # stack=None: reclassifica (o classificador pode ter mudado).
            enriched = enrich(replace(to_posting(job), stack=None))
            fields = ("level", "contract", "salary_min", "salary_max", "stack")
            if any(getattr(job, f) != getattr(enriched, f) for f in fields):
                for f in fields:
                    setattr(job, f, getattr(enriched, f))
                changed += 1
        return changed

    def unscreened(self) -> Sequence[Job]:
        return self.s.scalars(select(Job).where(~exists().where(Score.job_id == Job.id))).all()

    def save_screening(self, job: Job, reason: str | None) -> None:
        self.s.add(Score(job_id=job.id, filter_reason=reason))

    def needing_similarity(self) -> Sequence[Score]:
        return self.s.scalars(
            select(Score)
            .join(Score.job)
            .where(
                Score.filter_reason.is_(None),
                Score.embed_similarity.is_(None),
                Job.source.not_in(LINK_ONLY),
                Job.closed_at.is_(None),
            )
        ).all()

    def top_unscored(self, n: int) -> Sequence[Score]:
        """Melhores por similaridade que ainda não passaram pelo LLM (inclui sobras de
        noites anteriores, que assim não se perdem)."""
        return self.s.scalars(
            select(Score)
            .join(Score.job)
            .where(
                Job.closed_at.is_(None),
                Score.filter_reason.is_(None),
                Score.embed_similarity.is_not(None),
                Score.llm_score.is_(None),
            )
            .order_by(Score.embed_similarity.desc())
            .limit(n)
        ).all()

    def save_llm_score(
        self, score: Score, value: int, rationale: str, red_flags: list[str], model: str
    ) -> None:
        score.llm_score, score.rationale = value, rationale
        score.red_flags, score.model, score.scored_at = red_flags, model, utcnow()

    def reset_screening(self) -> int:
        """Apaga o resultado do filtro das vagas que foram cortadas, para filtrar de novo."""
        cut = self.s.scalars(select(Score).where(Score.filter_reason.is_not(None))).all()
        for sc in cut:
            self.s.delete(sc)
        return len(cut)

    def refilter(self, reason_for: Callable[[Job], str | None]) -> tuple[int, int]:
        """Passa o filtro de novo nas vagas abertas e sem decisão, mantendo as notas.
        Devolve (cortadas que voltaram, vagas que saíram)."""
        decided = select(Application.job_id).where(Application.status != ApplicationStatus.QUEUED)
        back = cut = 0
        for score, job in self.s.execute(
            select(Score, Job)
            .join(Job, Score.job_id == Job.id)
            .where(Job.closed_at.is_(None), Job.id.not_in(decided))
        ):
            if score.filter_reason and not is_filter_reason(score.filter_reason):
                continue
            reason = reason_for(job)
            back += score.filter_reason is not None and reason is None
            cut += score.filter_reason is None and reason is not None
            score.filter_reason = reason
        self.s.flush()
        return back, cut

    def reset_llm_scores(self) -> int:
        """Apaga as notas do LLM de vagas ainda sem decisão, para reavaliar (ex.: depois de
        mudar o prompt ou o modelo). Decididas (aplicadas/descartadas) ficam como estão."""
        decided = select(Application.job_id).where(Application.status != ApplicationStatus.QUEUED)
        scores = self.s.scalars(
            select(Score).where(Score.llm_score.is_not(None), Score.job_id.not_in(decided))
        ).all()
        for sc in scores:
            sc.llm_score = sc.rationale = sc.model = sc.scored_at = None
            sc.red_flags = []
        return len(scores)

    def ranked(self, limit: int, since: datetime | None = None) -> Sequence[Score]:
        q = select(Score).where(Score.llm_score.is_not(None))
        if since:
            q = q.where(Score.scored_at >= since)
        return self.s.scalars(
            q.order_by(Score.llm_score.desc(), Score.embed_similarity.desc()).limit(limit)
        ).all()

    # --------------------------------------------------------------------- runs

    def mark_interrupted_runs(self) -> int:
        """Execuções que ficaram como ``running`` foram mortas no meio (PC desligado,
        processo encerrado). Como só um pipeline roda por vez, ao começar outro elas viram
        ``failed``. Os dados que já gravaram continuam valendo: as etapas são idempotentes,
        então a nova execução segue de onde aquela parou."""
        stale = self.s.scalars(select(Run).where(Run.status == RunStatus.RUNNING)).all()
        for run in stale:
            run.status = RunStatus.FAILED
            run.errors = [*(run.errors or []), "execução interrompida (processo encerrado)"]
        return len(stale)

    def start_run(self) -> Run:
        run = Run(stats={}, errors=[])
        self.s.add(run)
        self.s.flush()
        return run
