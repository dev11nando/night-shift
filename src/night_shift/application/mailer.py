"""Rascunho, envio e respostas dos e-mails para empresas, pelo Gmail.

A permissão do Google deixa enviar, então quem impede envio sozinho é este arquivo:

- ``send`` só aceita o texto que você aprovou na tela e recusa se ele não for o salvo;
- só a rota do botão Enviar chama ``send`` (``tests/test_gmail.py`` confere isso);
- todo envio passa por um rascunho. O Google apaga o rascunho ao enviar, então, se a internet
  cair no meio, dá para saber se saiu e nunca mandar duas vezes."""

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formataddr, parseaddr
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from night_shift.adapters.gmail import GmailUnreachable
from night_shift.adapters.gmail.client import GmailClient, GmailNotFound, ThreadMessage
from night_shift.adapters.storage.models import Outreach, utcnow
from night_shift.adapters.storage.outreach import OutreachRepository
from night_shift.domain.enums import OutreachStatus

WATCH_DAYS = 90
_BOUNCE = re.compile(r"^(mailer-daemon|postmaster)@", re.IGNORECASE)


class MailerError(Exception):
    """Não dá para fazer isso com esta mensagem agora."""


@dataclass(frozen=True)
class Approved:
    """O e-mail exatamente como estava na tela quando você clicou."""

    to: str
    subject: str
    body: str


@dataclass(frozen=True)
class Checked:
    replies: int = 0
    sent: int = 0  # rascunhos que você enviou pelo próprio Gmail
    bounced: int = 0


def compose(mail: Approved, sender: str, cv: Path) -> EmailMessage:
    msg = EmailMessage(policy=SMTP)
    msg["From"], msg["To"], msg["Subject"] = sender, mail.to, mail.subject
    msg.set_content(mail.body)
    msg.add_attachment(cv.read_bytes(), maintype="application", subtype="pdf", filename=cv.name)
    return msg


def reply_kind(m: ThreadMessage) -> str:
    """``bounce`` (não chegou), ``auto`` (resposta automática) ou ``reply``."""
    if _BOUNCE.match(parseaddr(m.sender)[1]) or "x-failed-recipients" in m.headers:
        return "bounce"
    return "auto" if m.headers.get("auto-submitted", "no").lower() != "no" else "reply"


class Mailer:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        gmail: GmailClient,
        cv: Callable[[], Path | None],
        name: Callable[[], str],
    ) -> None:
        self.sessions, self.gmail, self._cv, self._name = sessions, gmail, cv, name
        # Um de cada vez: o segundo clique espera e encontra a mensagem já enviada.
        self._lock = threading.Lock()

    def _load(self, message_id: int) -> tuple[Approved, str | None, str | None]:
        with self.sessions() as s:
            row = s.get_one(Outreach, message_id)
            if row.status is not OutreachStatus.DRAFT:
                raise MailerError("esta mensagem já mudou de situação")
            mail = Approved(row.to_address or "", row.subject, row.body)
            return mail, row.gmail_draft_id, row.gmail_thread_id

    def _save_draft(self, message_id: int, mail: Approved, draft_id: str | None) -> str:
        cv = self._cv()
        if cv is None:
            raise MailerError("não achei o PDF do CV para anexar; gere em Meu perfil")
        if not mail.to:
            raise MailerError("falta o e-mail de destino")
        message = compose(mail, formataddr((self._name(), self.gmail.email())), cv)
        try:
            draft = self.gmail.save_draft(message, draft_id)
        except GmailNotFound:  # você apagou o rascunho no Gmail
            draft = self.gmail.save_draft(message)
        with self.sessions.begin() as s:
            row = s.get_one(Outreach, message_id)
            row.gmail_draft_id, row.gmail_thread_id = draft.id, draft.thread_id
        return draft.id

    def _mark_sent(self, message_id: int, thread_id: str | None, at=None) -> None:
        with self.sessions.begin() as s:
            row = OutreachRepository(s).set_status(message_id, OutreachStatus.SENT)
            row.gmail_draft_id = None
            row.gmail_thread_id = thread_id or row.gmail_thread_id
            if at is not None:
                row.sent_at = row.company.last_contacted_at = at

    def _already_sent(self, message_id: int, thread_id: str | None) -> bool:
        """O rascunho saiu sem a gente saber (queda no meio, ou você enviou pelo Gmail)?"""
        if not thread_id:
            return False
        try:
            mine = [m for m in self.gmail.thread(thread_id) if m.mine]
        except GmailNotFound:
            return False
        if mine:
            self._mark_sent(message_id, thread_id, mine[0].at)
        return bool(mine)

    def draft(self, message_id: int) -> None:
        with self._lock:
            mail, draft_id, thread_id = self._load(message_id)
            if not self._already_sent(message_id, thread_id):
                self._save_draft(message_id, mail, draft_id)

    def send(self, message_id: int, approved: Approved) -> None:
        with self._lock:
            mail, draft_id, thread_id = self._load(message_id)
            if mail != approved:
                raise MailerError("o texto mudou depois que você conferiu; olhe de novo")
            if self._already_sent(message_id, thread_id):
                return
            draft_id = self._save_draft(message_id, mail, draft_id)
            try:
                sent_thread = self.gmail.send_draft(draft_id)
            except GmailUnreachable as e:
                sent_thread = None
                try:
                    pending = self.gmail.draft_exists(draft_id)
                except GmailUnreachable:
                    raise MailerError(
                        "a internet caiu no envio e não sei se saiu. Clique em Enviar de novo "
                        "quando voltar: eu confiro antes e não mando duas vezes"
                    ) from e
                if pending:
                    raise MailerError("o Gmail não respondeu e o e-mail não saiu") from e
            self._mark_sent(message_id, sent_thread)

    def check(self) -> Checked:
        """Olha só as conversas dos e-mails que saíram daqui nos últimos 90 dias."""
        cutoff = utcnow() - timedelta(days=WATCH_DAYS)
        with self.sessions() as s:
            rows = s.execute(
                select(Outreach.id, Outreach.gmail_thread_id, Outreach.status, Outreach.reply_at)
                .where(
                    Outreach.gmail_thread_id.is_not(None),
                    or_(
                        Outreach.status == OutreachStatus.DRAFT,
                        Outreach.status.in_([OutreachStatus.SENT, OutreachStatus.REPLIED])
                        & (Outreach.sent_at >= cutoff),
                    ),
                )
                .order_by(Outreach.id)
            ).all()
        found = {"reply": 0, "auto": 0, "bounce": 0}
        sent = 0
        for message_id, thread_id, status, seen in rows:
            if status is OutreachStatus.DRAFT:
                with self._lock:
                    try:
                        self._load(message_id)
                    except MailerError:
                        continue  # saiu pelo botão enquanto a gente olhava
                    if not self._already_sent(message_id, thread_id):
                        continue
                sent += 1
            if kind := self._read_reply(message_id, thread_id, seen):
                found[kind] += 1
        return Checked(found["reply"], sent, found["bounce"])

    def _read_reply(self, message_id: int, thread_id: str, seen) -> str | None:
        try:
            thread = self.gmail.thread(thread_id)
        except GmailNotFound:
            return None
        # O banco devolve a data sem fuso; compara sem fuso dos dois lados.
        after = seen.replace(tzinfo=None) if seen else None
        new = [
            m
            for m in thread
            if not m.mine and not m.draft and (not after or m.at.replace(tzinfo=None) > after)
        ]
        if not new:
            return None
        # Uma pessoa vale mais que o aviso automático que veio depois.
        best = next((m for m in reversed(new) if reply_kind(m) == "reply"), new[-1])
        kind = reply_kind(best)
        with self.sessions.begin() as s:
            row = s.get_one(Outreach, message_id)
            if row.reply_kind == "reply" and kind != "reply":
                row.reply_at = new[-1].at  # só anota que já viu
                return None
            row.reply_at, row.reply_kind = new[-1].at, kind
            row.reply_from, row.reply_snippet = best.sender[:300], best.snippet[:1000]
            if kind == "reply" and row.status is OutreachStatus.SENT:
                row.status = OutreachStatus.REPLIED
        return kind
