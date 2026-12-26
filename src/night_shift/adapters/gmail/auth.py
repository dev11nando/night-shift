"""Autorização do Gmail: fluxo do Google para app de desktop (loopback + PKCE).

O navegador volta para o próprio painel com um código, que vira um refresh token. Ele fica
em ``secrets/`` (fora do git), cifrado pelo Windows (DPAPI): só abre no seu usuário."""

import base64
import hashlib
import json
import os
import secrets
import sys
import threading
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

import httpx

from night_shift.adapters.gmail import GmailDisconnected, GmailError, GmailUnreachable

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SCOPES = (
    # Cria rascunhos. Também permite ENVIAR: a trava é nossa (application/mailer.py).
    "https://www.googleapis.com/auth/gmail.compose",
    # Lê as respostas. O código só abre as conversas dos e-mails que saíram daqui.
    "https://www.googleapis.com/auth/gmail.readonly",
)
LOGIN_TTL = 600


def _protect(data: bytes) -> bytes:
    if sys.platform != "win32":
        return data
    import win32crypt

    return win32crypt.CryptProtectData(data, "night-shift", None, None, None, 0)


def _unprotect(data: bytes) -> bytes:
    if sys.platform != "win32":
        return data
    import win32crypt

    return win32crypt.CryptUnprotectData(data, None, None, None, 0)[1]


@dataclass(frozen=True)
class _Login:
    state: str
    verifier: str
    redirect: str
    expires: float


class GmailAuth:
    def __init__(self, folder: Path, http: httpx.Client | None = None) -> None:
        self.client_file = folder / "google_client.json"
        self.token_file = folder / "gmail_token.bin"
        self.http = http or httpx.Client(timeout=30)
        self._login: _Login | None = None
        self._access: tuple[str, float] | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------- arquivos

    @property
    def configured(self) -> bool:
        return self.client_file.is_file()

    @property
    def connected(self) -> bool:
        return self.configured and self.token_file.is_file()

    def save_client(self, content: str) -> None:
        """Guarda o arquivo baixado do Google Cloud, se for do tipo certo."""
        try:
            data = json.loads(content)
            app = data["installed"]
            ok = isinstance(app["client_id"], str) and isinstance(app["client_secret"], str)
        except (ValueError, KeyError, TypeError):
            ok = False
        if not ok:
            raise GmailError(
                "este arquivo não serve: crie o cliente OAuth do tipo “App para computador” e "
                "baixe o JSON dele"
            )
        self._forget()  # um token de outro cliente não funciona com este
        self._write(self.client_file, json.dumps({"installed": app}).encode())

    def _client(self) -> dict[str, str]:
        try:
            return json.loads(self.client_file.read_text(encoding="utf-8"))["installed"]
        except (OSError, ValueError, KeyError) as e:
            raise GmailDisconnected("falta o arquivo do Google Cloud") from e

    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.chmod(0o600)
        os.replace(tmp, path)

    def _forget(self) -> None:
        self._access = None
        self.token_file.unlink(missing_ok=True)

    # ---------------------------------------------------------------------- login

    def start(self, redirect: str) -> str:
        """Endereço do Google para você autorizar."""
        client = self._client()
        login = _Login(
            state=secrets.token_urlsafe(32),
            verifier=secrets.token_urlsafe(64),
            redirect=redirect,
            expires=time.monotonic() + LOGIN_TTL,
        )
        self._login = login
        digest = hashlib.sha256(login.verifier.encode()).digest()
        return f"{AUTH_URL}?" + urlencode(
            {
                "client_id": client["client_id"],
                "redirect_uri": redirect,
                "response_type": "code",
                "scope": " ".join(SCOPES),
                "state": login.state,
                "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
                "code_challenge_method": "S256",
                "access_type": "offline",
                "prompt": "consent",
            }
        )

    def finish(self, state: str, code: str) -> None:
        """Troca o código pelo token. Só vale para o login que este painel começou."""
        login = self._login
        if (
            login is None
            or not secrets.compare_digest(login.state.encode(), state.encode())
            or time.monotonic() > login.expires
        ):
            raise GmailError("esse login não vale mais; clique em Ligar o Gmail de novo")
        self._login = None
        data = self._token(
            grant_type="authorization_code",
            code=code,
            code_verifier=login.verifier,
            redirect_uri=login.redirect,
        )
        refresh = data.get("refresh_token")
        if not refresh:
            raise GmailError("o Google não devolveu o acesso; tente ligar de novo")
        if missing := set(SCOPES) - set(str(data.get("scope", "")).split()):
            self._revoke(refresh)
            names = ", ".join(sorted(s.rsplit("/", 1)[1] for s in missing))
            raise GmailError(f"faltou marcar todas as permissões na tela do Google ({names})")
        self._write(self.token_file, _protect(refresh.encode()))
        self._keep(data)

    def _token(self, **form: str) -> dict:
        client = self._client()
        form |= {"client_id": client["client_id"], "client_secret": client["client_secret"]}
        try:
            r = self.http.post(TOKEN_URL, data=form)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise GmailUnreachable("o Google não respondeu; confira a internet") from e
        if r.status_code == 200 and data.get("access_token"):
            return data
        if data.get("error") == "invalid_grant" and form["grant_type"] == "refresh_token":
            self._forget()
            raise GmailDisconnected("a autorização do Gmail não vale mais; ligue de novo")
        raise GmailError(f"o Google recusou: {data.get('error_description') or data.get('error')}")

    def _keep(self, data: dict) -> str:
        self._access = (data["access_token"], time.monotonic() + data.get("expires_in", 3600) - 60)
        return data["access_token"]

    def access_token(self, *, renew: bool = False) -> str:
        with self._lock:
            if self._access and not renew and time.monotonic() < self._access[1]:
                return self._access[0]
            if not self.token_file.is_file():
                raise GmailDisconnected("o Gmail não está ligado")
            try:
                refresh = _unprotect(self.token_file.read_bytes()).decode()
            except Exception as e:  # cifrado por outro usuário do Windows ou corrompido
                self._forget()
                raise GmailDisconnected("não consegui abrir a autorização; ligue de novo") from e
            return self._keep(self._token(grant_type="refresh_token", refresh_token=refresh))

    def _revoke(self, token: str) -> None:
        with suppress(httpx.HTTPError):
            self.http.post(REVOKE_URL, data={"token": token})

    def disconnect(self) -> None:
        """Apaga daqui e pede ao Google para cancelar a autorização."""
        with suppress(Exception):  # sem arquivo ou ilegível: só apaga
            self._revoke(_unprotect(self.token_file.read_bytes()).decode())
        self._forget()
