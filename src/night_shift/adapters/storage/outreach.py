from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from night_shift.adapters.storage.models import Company, Outreach, utcnow
from night_shift.domain.enums import OutreachStatus

RECONTACT_DAYS = 60
RECHECK_DAYS = 30

# Ordem de prioridade para escolher quem recebe mensagem primeiro.
SECTOR_PRIORITY = {"fintech": 0, "banco_digital": 1, "ia": 2, "fundo": 3, "tech": 4}


class OutreachRepository:
    def __init__(self, session: Session) -> None:
        self.s = session

    # ---------------------------------------------------------------- descoberta

    def needing_discovery(self, limit: int = 1000) -> Sequence[Company]:
        """Empresas com site, nunca varridas ou varridas há mais de 30 dias."""
        cutoff = utcnow() - timedelta(days=RECHECK_DAYS)
        return self.s.scalars(
            select(Company)
            .where(
                Company.website.is_not(None),
                or_(Company.contact_checked_at.is_(None), Company.contact_checked_at < cutoff),
            )
            .order_by(Company.name)
            .limit(limit)
        ).all()

    def reset_discovery(self) -> int:
        """Marca todas as empresas para serem varridas de novo na próxima etapa de contatos."""
        companies = self.s.scalars(select(Company).where(Company.website.is_not(None))).all()
        for c in companies:
            c.contact_checked_at = None
        return len(companies)

    def save_discovery(self, company: Company, contact, source_url, careers_url, about) -> None:
        # Contato do YAML (manual) nunca é trocado pelo descoberto.
        manual = company.contact_source_url == "config/companies.yaml"
        if contact and not manual:
            company.outreach_contact, company.contact_source_url = contact, source_url
        if company.outreach_contact:
            # Rascunhos já escritos sem destinatário ganham o e-mail achado agora.
            for draft in self.s.scalars(
                select(Outreach).where(
                    Outreach.company_id == company.id,
                    Outreach.status == OutreachStatus.DRAFT,
                    Outreach.to_address.is_(None),
                )
            ):
                draft.to_address = company.outreach_contact
        company.careers_url = careers_url or company.careers_url
        company.about = about or company.about
        company.contact_checked_at = utcnow()

    # ------------------------------------------------------------------ mensagens

    def generated_today(self) -> int:
        today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        return self.s.scalar(select(func.count(Outreach.id)).where(Outreach.created_at >= today))

    def candidates(self, limit: int) -> list[Company]:
        """Empresas sem mensagem pendente e sem contato nos últimos 60 dias. Primeiro as que
        têm e-mail, depois por setor e as que têm descrição (mensagem mais específica)."""
        cutoff = utcnow() - timedelta(days=RECONTACT_DAYS)
        busy = select(Outreach.company_id).where(
            or_(
                Outreach.status == OutreachStatus.DRAFT,
                (Outreach.status.in_([OutreachStatus.SENT, OutreachStatus.REPLIED]))
                & (Outreach.sent_at >= cutoff),
            )
        )
        # Comparação de data no SQL: o SQLite devolve datetime sem fuso.
        rows = list(
            self.s.scalars(
                select(Company).where(
                    Company.id.not_in(busy),
                    or_(Company.last_contacted_at.is_(None), Company.last_contacted_at < cutoff),
                )
            ).all()
        )
        rows.sort(
            key=lambda c: (
                c.outreach_contact is None,
                SECTOR_PRIORITY.get(c.sector or "", 9),
                c.about is None,
                c.name,
            )
        )
        return rows[:limit]

    def save_message(self, company: Company, msg) -> Outreach:
        row = Outreach(
            company_id=company.id,
            to_address=company.outreach_contact,
            subject=msg.subject,
            body=msg.email_body,
        )
        self.s.add(row)
        self.s.flush()
        return row

    def by_status(
        self, *statuses: OutreachStatus, with_email: bool | None = None, limit: int = 200
    ) -> Sequence[Outreach]:
        """Mensagens nesses status; ``with_email`` True/False separa as que já têm
        destinatário das que não têm (None = todas)."""
        q = select(Outreach).where(Outreach.status.in_(statuses))
        if with_email is True:
            q = q.where(Outreach.to_address.is_not(None))
        elif with_email is False:
            q = q.where(Outreach.to_address.is_(None))
        return self.s.scalars(q.order_by(Outreach.created_at.desc()).limit(limit)).all()

    def drafts_with_email(self) -> int:
        return self.s.scalar(
            select(func.count(Outreach.id)).where(
                Outreach.status == OutreachStatus.DRAFT, Outreach.to_address.is_not(None)
            )
        )

    def counts(self) -> dict[str, int]:
        rows = self.s.execute(select(Outreach.status, func.count()).group_by(Outreach.status)).all()
        return {str(status): n for status, n in rows}

    def undo(self, row: Outreach) -> None:
        """Volta um passo: "responderam" volta a enviada (com a data do envio); enviada e
        descartada voltam a rascunho."""
        if row.status is OutreachStatus.REPLIED:
            row.status = OutreachStatus.SENT
        else:
            row.status, row.sent_at = OutreachStatus.DRAFT, None
        self.s.flush()
        # O último contato passa a ser o de outra mensagem enviada, se houver.
        row.company.last_contacted_at = self.s.scalar(
            select(func.max(Outreach.sent_at)).where(
                Outreach.company_id == row.company_id,
                Outreach.status.in_([OutreachStatus.SENT, OutreachStatus.REPLIED]),
            )
        )
        self.s.flush()

    def set_status(self, outreach_id: int, status: OutreachStatus) -> Outreach:
        row = self.s.get_one(Outreach, outreach_id)
        row.status = status
        if status is OutreachStatus.SENT:
            row.sent_at = utcnow()
            row.company.last_contacted_at = row.sent_at
        elif status is OutreachStatus.DRAFT:  # desfazer "enviado"
            row.sent_at = None
            row.company.last_contacted_at = None
        self.s.flush()
        return row
