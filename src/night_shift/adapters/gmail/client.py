"""As poucas chamadas da API do Gmail que o sistema usa. Não busca na caixa de entrada: só
abre conversas pelo id, e só as que começaram aqui."""

import base64
import html
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any
from urllib.parse import quote

import httpx

from night_shift.adapters.gmail import GmailDisconnected, GmailError, GmailUnreachable
from night_shift.adapters.gmail.auth import GmailAuth

API = "https://gmail.googleapis.com/gmail/v1/users/me"
HEADERS = ("From", "Auto-Submitted", "X-Failed-Recipients")


class GmailNotFound(GmailError):
    pass


@dataclass(frozen=True)
class ThreadMessage:
    at: datetime
    labels: frozenset[str]
    sender: str
    snippet: str
    headers: dict[str, str]  # nomes em minúsculas

    @property
    def mine(self) -> bool:
        return "SENT" in self.labels

    @property
    def draft(self) -> bool:
        return "DRAFT" in self.labels


@dataclass(frozen=True)
class Draft:
    id: str
    thread_id: str


class GmailClient:
    def __init__(self, auth: GmailAuth) -> None:
        self.auth = auth

    def _call(self, method: str, path: str, **kw: Any) -> dict:
        for renew in (False, True):
            token = self.auth.access_token(renew=renew)
            try:
                r = self.auth.http.request(
                    method, f"{API}{path}", headers={"Authorization": f"Bearer {token}"}, **kw
                )
            except httpx.HTTPError as e:
                raise GmailUnreachable("o Gmail não respondeu; confira a internet") from e
            if r.status_code != 401:
                break
        if r.status_code == 401:
            raise GmailDisconnected("o Gmail recusou a autorização; ligue de novo")
        if r.status_code == 404:
            raise GmailNotFound("não está mais no Gmail")
        if r.status_code >= 500:
            raise GmailUnreachable("o Gmail está com problema agora; tente mais tarde")
        try:
            data = r.json() if r.content else {}
        except ValueError as e:
            raise GmailUnreachable("o Gmail deu uma resposta estranha") from e
        if r.status_code >= 400:
            error = data.get("error")
            detail = error.get("message") if isinstance(error, dict) else error
            raise GmailError(f"o Gmail recusou: {detail or r.status_code}")
        return data

    def email(self) -> str:
        return self._call("GET", "/profile")["emailAddress"]

    def save_draft(self, message: EmailMessage, draft_id: str | None = None) -> Draft:
        """Cria, ou troca o conteúdo do rascunho que já existe."""
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        body = {"message": {"raw": raw}}
        if draft_id:
            data = self._call("PUT", f"/drafts/{quote(draft_id, safe='')}", json=body)
        else:
            data = self._call("POST", "/drafts", json=body)
        return Draft(data["id"], data["message"]["threadId"])

    def draft_exists(self, draft_id: str) -> bool:
        try:
            self._call("GET", f"/drafts/{quote(draft_id, safe='')}", params={"format": "minimal"})
        except GmailNotFound:
            return False
        return True

    def send_draft(self, draft_id: str) -> str:
        """ENVIA de verdade e devolve o id da conversa. Só o ``Mailer.send`` pode chamar."""
        return self._call("POST", "/drafts/send", json={"id": draft_id})["threadId"]

    def thread(self, thread_id: str) -> list[ThreadMessage]:
        data = self._call(
            "GET",
            f"/threads/{quote(thread_id, safe='')}",
            params={"format": "metadata", "metadataHeaders": list(HEADERS)},
        )
        out = []
        for m in data.get("messages", []):
            headers = {
                h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])
            }
            out.append(
                ThreadMessage(
                    at=datetime.fromtimestamp(int(m["internalDate"]) / 1000, UTC),
                    labels=frozenset(m.get("labelIds", [])),
                    sender=headers.get("from", ""),
                    snippet=html.unescape(m.get("snippet", "")),
                    headers=headers,
                )
            )
        return sorted(out, key=lambda m: m.at)
