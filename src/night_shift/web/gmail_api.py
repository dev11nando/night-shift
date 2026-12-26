"""API do Gmail: ligar a conta, rascunho, envio com o seu clique e respostas."""

import threading
import time
from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session, sessionmaker

from night_shift.adapters.gmail import GmailDisconnected, GmailError
from night_shift.adapters.gmail.auth import GmailAuth
from night_shift.adapters.gmail.client import GmailClient
from night_shift.adapters.storage.models import Outreach
from night_shift.application.mailer import Approved, Checked, Mailer, MailerError
from night_shift.web.api import from_app
from night_shift.web.messages_api import MessageIn, MessageRow, message_row, outreach_cv

CHECK_EVERY = 120  # segundos


class GmailStatus(BaseModel):
    configured: bool  # já tem o arquivo do Google Cloud
    connected: bool
    email: str | None
    error: str | None


class ClientIn(BaseModel):
    content: str = Field(max_length=20_000)


class ConnectOut(BaseModel):
    url: str


class CheckOut(BaseModel):
    replies: int
    sent: int
    bounced: int


def build_gmail_api(
    sessions: sessionmaker[Session],
    auth: GmailAuth,
    cv_dir: Path | None,
    sender_name: Callable[[], str],
) -> APIRouter:
    api = APIRouter(prefix="/api", tags=["gmail"])
    write = [Depends(from_app)]
    gmail = GmailClient(auth)
    mailer = Mailer(sessions, gmail, lambda: outreach_cv(cv_dir), sender_name)
    known: dict[str, str | None] = {"email": None, "error": None}
    checking = threading.Lock()
    last_check = [0.0]

    def attempt[T](work: Callable[[], T]) -> T:
        try:
            return work()
        except NoResultFound as e:
            raise HTTPException(404, "mensagem não encontrada") from e
        except MailerError as e:
            raise HTTPException(409, str(e)) from e
        except GmailError as e:
            if isinstance(e, GmailDisconnected):
                known["error"] = str(e)
            raise HTTPException(502, str(e)) from e

    def row(message_id: int) -> MessageRow:
        with sessions() as s:
            return message_row(s.get_one(Outreach, message_id))

    @api.get("/gmail")
    def status() -> GmailStatus:
        if auth.connected and known["email"] is None:
            try:
                known["email"], known["error"] = gmail.email(), None
            except GmailError as e:
                known["error"] = str(e)
        return GmailStatus(
            configured=auth.configured,
            connected=auth.connected,
            email=known["email"] if auth.connected else None,
            error=known["error"],
        )

    @api.post("/gmail/client", dependencies=write)
    def client(body: ClientIn) -> GmailStatus:
        try:
            auth.save_client(body.content)
        except GmailError as e:
            raise HTTPException(422, str(e)) from e
        known.update(email=None, error=None)
        return status()

    @api.post("/gmail/connect", dependencies=write)
    def connect(request: Request) -> ConnectOut:
        # Endereço sem caminho, como no exemplo do Google para app de computador; a raiz do
        # painel repassa a volta para /api/gmail/callback.
        return ConnectOut(url=attempt(lambda: auth.start(f"http://127.0.0.1:{request.url.port}")))

    @api.get("/gmail/callback", include_in_schema=False)
    def callback(state: str = "", code: str = "", error: str = "") -> RedirectResponse:
        known.update(email=None, error=None)
        try:
            if error or not code:
                raise GmailError("você não autorizou o acesso; o Gmail continua desligado")
            auth.finish(state, code)
        except GmailError as e:
            known["error"] = str(e)
        return RedirectResponse("/app/#/perfil")

    @api.post("/gmail/disconnect", dependencies=write)
    def disconnect() -> GmailStatus:
        auth.disconnect()
        known.update(email=None, error=None)
        return status()

    @api.post("/gmail/check", dependencies=write)
    def check(force: bool = False) -> CheckOut:
        with checking:
            result = Checked()
            if auth.connected and (force or time.monotonic() - last_check[0] > CHECK_EVERY):
                result = attempt(mailer.check)
                last_check[0] = time.monotonic()
        return CheckOut(**vars(result))

    @api.post("/messages/{message_id}/draft", dependencies=write)
    def draft(message_id: int) -> MessageRow:
        attempt(lambda: mailer.draft(message_id))
        return row(message_id)

    @api.post("/messages/{message_id}/send", dependencies=write)
    def send(message_id: int, body: MessageIn) -> MessageRow:
        """``body`` é o que estava na tela quando você confirmou."""
        attempt(lambda: mailer.send(message_id, Approved(body.to, body.subject, body.body)))
        return row(message_id)

    return api
