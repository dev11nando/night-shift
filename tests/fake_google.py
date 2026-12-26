"""Google de mentira: login, rascunhos, envio e conversas, em memória."""

import base64
import json
import time
from email import message_from_bytes, policy
from urllib.parse import parse_qs, unquote

import httpx

from night_shift.adapters.gmail.auth import SCOPES

CLIENT = json.dumps({"installed": {"client_id": "id-teste", "client_secret": "segredo-teste"}})


class FakeGoogle:
    def __init__(self) -> None:
        self.scope = " ".join(SCOPES)
        self.drafts: dict[str, dict] = {}
        self.threads: dict[str, list[dict]] = {}
        self.sent: list = []  # e-mails que saíram, já abertos
        self.calls: list[str] = []
        self.forms: list[dict] = []
        self.revoked = False
        self.drop: str | None = None  # "antes" ou "depois" de enviar, e "tudo" fora do ar
        self._n = 0

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handle))

    def receive(self, thread: str, sender: str, text: str = "Olá", **headers: str) -> None:
        self._message(thread, ["INBOX"], sender, text, headers)

    def _message(self, thread, labels, sender, text, headers=None) -> None:
        self._n += 1
        pairs = {"From": sender} | {k.replace("_", "-"): v for k, v in (headers or {}).items()}
        self.threads.setdefault(thread, []).append(
            {
                "internalDate": str(int(time.time() * 1000) + self._n),
                "labelIds": labels,
                "snippet": text,
                "payload": {"headers": [{"name": k, "value": v} for k, v in pairs.items()]},
            }
        )

    def send_from_gmail(self, draft_id: str) -> str:
        """O mesmo que apertar Enviar no próprio Gmail."""
        draft = self.drafts.pop(draft_id)
        self.sent.append(draft["mail"])
        self._message(draft["thread"], ["SENT"], "eu@gmail.com", "enviado")
        return draft["thread"]

    def handle(self, req: httpx.Request) -> httpx.Response:
        path = unquote(req.url.path)
        self.calls.append(f"{req.method} {path}")
        if self.drop == "tudo":
            raise httpx.ConnectError("sem rede")
        if req.url.host == "oauth2.googleapis.com":
            return self._oauth(path, req)
        if self.revoked or req.headers.get("Authorization") != "Bearer acesso":
            return httpx.Response(401, json={"error": {"message": "credenciais"}})
        path = path.removeprefix("/gmail/v1/users/me")
        if path == "/profile":
            return httpx.Response(200, json={"emailAddress": "eu@gmail.com"})
        if path == "/drafts/send":
            draft_id = json.loads(req.content)["id"]
            if draft_id not in self.drafts:
                return httpx.Response(404, json={"error": {"message": "Not Found"}})
            if self.drop == "antes":
                self.drop = None
                raise httpx.ReadTimeout("caiu")
            thread = self.send_from_gmail(draft_id)
            if self.drop == "depois":
                self.drop = None
                raise httpx.ReadTimeout("caiu")
            if self.drop == "depois e continua":
                self.drop = "tudo"
                raise httpx.ReadTimeout("caiu")
            return httpx.Response(200, json={"id": "m", "threadId": thread})
        if path.startswith("/drafts"):
            return self._draft(path.removeprefix("/drafts").strip("/"), req)
        messages = self.threads.get(path.removeprefix("/threads/"))
        if messages is None:
            return httpx.Response(404, json={"error": {"message": "Not Found"}})
        return httpx.Response(200, json={"messages": messages})

    def _oauth(self, path: str, req: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
        self.forms.append(form)
        if path == "/revoke":
            self.revoked = True
            return httpx.Response(200, json={})
        if self.revoked:
            return httpx.Response(400, json={"error": "invalid_grant"})
        data = {"access_token": "acesso", "expires_in": 3600, "scope": self.scope}
        if form["grant_type"] == "authorization_code":
            data["refresh_token"] = "renovacao-secreta"
        return httpx.Response(200, json=data)

    def _draft(self, draft_id: str, req: httpx.Request) -> httpx.Response:
        if draft_id and draft_id not in self.drafts:
            return httpx.Response(404, json={"error": {"message": "Not Found"}})
        if req.method != "GET":
            raw = base64.urlsafe_b64decode(json.loads(req.content)["message"]["raw"])
            if not draft_id:
                self._n += 1
                draft_id = f"d{self._n}"
                self.drafts[draft_id] = {"thread": f"t{self._n}"}
            self.drafts[draft_id]["mail"] = message_from_bytes(raw, policy=policy.default)
        thread = self.drafts[draft_id]["thread"]
        return httpx.Response(200, json={"id": draft_id, "message": {"threadId": thread}})
