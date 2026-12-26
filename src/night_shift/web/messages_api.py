"""API das mensagens para empresas sem vaga aberta. Nada aqui envia; o envio, com o seu clique,
fica em web/gmail_api.py."""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy.orm import Session, sessionmaker

from night_shift.adapters.storage.models import Outreach
from night_shift.adapters.storage.outreach import OutreachRepository
from night_shift.application.outreach import linkedin_people_search
from night_shift.domain.enums import OutreachStatus
from night_shift.web.api import UtcTime, from_app

View = Literal["prontas", "sem-email", "enviadas", "descartadas"]
VIEWS: dict[View, tuple[tuple[OutreachStatus, ...], bool | None]] = {
    "prontas": ((OutreachStatus.DRAFT,), True),
    "sem-email": ((OutreachStatus.DRAFT,), False),
    "enviadas": ((OutreachStatus.SENT, OutreachStatus.REPLIED), None),
    "descartadas": ((OutreachStatus.DISCARDED,), None),
}
ACTIONS = {
    "sent": (OutreachStatus.SENT, {OutreachStatus.DRAFT}),
    "discard": (OutreachStatus.DISCARDED, {OutreachStatus.DRAFT}),
    "replied": (OutreachStatus.REPLIED, {OutreachStatus.SENT}),
}
ADDRESS = re.compile(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+")


class Reply(BaseModel):
    at: UtcTime
    kind: Literal["reply", "auto", "bounce"]
    sender: str
    text: str  # só o começo, como o Gmail mostra na lista


class MessageRow(BaseModel):
    id: int
    company_id: int
    company: str
    about: str | None
    to: str | None
    contact_source: str | None  # página onde o e-mail está publicado
    linkedin_url: str
    subject: str
    body: str
    status: str
    created_at: UtcTime
    sent_at: UtcTime | None
    gmail_draft: bool  # tem rascunho no Gmail
    gmail_thread: str | None
    reply: Reply | None


class Messages(BaseModel):
    items: list[MessageRow]
    counts: dict[View, int]
    cv_name: str | None


class MessageIn(BaseModel):
    to: Annotated[str, StringConstraints(strip_whitespace=True, max_length=320)] = ""
    # Quebra de linha no assunto viraria outro cabeçalho do e-mail.
    subject: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\r\n]+$"
        ),
    ]
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class MessageAction(BaseModel):
    action: Literal["sent", "discard", "replied", "undo"]


def left_by_gmail(o: Outreach) -> bool:
    """Saiu mesmo, então não dá para "desfazer"."""
    return bool(o.gmail_thread_id) and not o.gmail_draft_id and o.status is OutreachStatus.SENT


def outreach_cv(cv_dir: Path | None) -> Path | None:
    """CV Python em português (código 11), o que vai anexo nestes e-mails."""
    found = sorted(cv_dir.glob("cv_*_11[0-9][0-9][0-9].pdf")) if cv_dir else []
    return found[0] if found else None


def message_row(o: Outreach) -> MessageRow:
    c = o.company
    source = c.contact_source_url or ""
    published = source.startswith("http") and o.to_address == c.outreach_contact
    return MessageRow(
        id=o.id,
        company_id=c.id,
        company=c.name,
        about=c.about,
        to=o.to_address,
        contact_source=source if published else None,
        linkedin_url=linkedin_people_search(c.name),
        subject=o.subject,
        body=o.body,
        status=o.status,
        created_at=o.created_at,
        sent_at=o.sent_at,
        gmail_draft=bool(o.gmail_draft_id),
        gmail_thread=o.gmail_thread_id,
        reply=Reply(
            at=o.reply_at, kind=o.reply_kind, sender=o.reply_from or "", text=o.reply_snippet or ""
        )
        if o.reply_kind and o.reply_at
        else None,
    )


def build_messages_api(sessions: sessionmaker[Session], cv_dir: Path | None = None) -> APIRouter:
    api = APIRouter(prefix="/api/messages", tags=["mensagens"])
    write = [Depends(from_app)]

    def session() -> Iterator[Session]:
        with sessions.begin() as s:
            yield s

    # scope="function": grava antes de responder (ver web/api.py).
    Db = Annotated[Session, Depends(session, scope="function")]

    def existing(s: Session, message_id: int) -> Outreach:
        row = s.get(Outreach, message_id)
        if row is None:
            raise HTTPException(404, "mensagem não encontrada")
        return row

    @api.get("")
    def messages(s: Db, view: View = "prontas") -> Messages:
        repo = OutreachRepository(s)
        statuses, has_email = VIEWS[view]
        counts, ready = repo.counts(), repo.drafts_with_email()
        return Messages(
            items=[message_row(o) for o in repo.by_status(*statuses, with_email=has_email)],
            counts={
                "prontas": ready,
                "sem-email": counts.get("draft", 0) - ready,
                "enviadas": counts.get("sent", 0) + counts.get("replied", 0),
                "descartadas": counts.get("discarded", 0),
            },
            cv_name=cv.name if (cv := outreach_cv(cv_dir)) else None,
        )

    @api.post("/{message_id}", dependencies=write)
    def edit(s: Db, message_id: int, body: MessageIn) -> MessageRow:
        row = existing(s, message_id)
        if row.status is not OutreachStatus.DRAFT:
            raise HTTPException(409, "só dá para editar o que ainda não foi enviado")
        if body.to and not ADDRESS.fullmatch(body.to):
            raise HTTPException(422, "este e-mail não parece válido")
        row.to_address = body.to or None
        row.subject, row.body = body.subject, body.body
        s.flush()
        return message_row(row)

    @api.post("/{message_id}/decision", dependencies=write)
    def decide(s: Db, message_id: int, body: MessageAction) -> MessageRow:
        row, repo = existing(s, message_id), OutreachRepository(s)
        if body.action == "undo":
            if left_by_gmail(row):
                raise HTTPException(409, "este e-mail já saiu pelo Gmail; não dá para desfazer")
            repo.undo(row)
        else:
            status, allowed = ACTIONS[body.action]
            if row.status not in allowed:
                raise HTTPException(409, "esta mensagem já mudou de situação")
            repo.set_status(message_id, status)
        return message_row(row)

    return api
