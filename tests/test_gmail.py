"""Gmail: login, rascunho com CV, envio só com o clique e respostas."""

import base64
import hashlib
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

import night_shift
from night_shift.adapters.gmail.auth import GmailAuth
from night_shift.adapters.storage import db
from night_shift.adapters.storage.models import Company, Outreach
from night_shift.domain.enums import OutreachStatus
from night_shift.web import gmail_api
from night_shift.web.app import create_app
from tests.fake_google import CLIENT, FakeGoogle

WRITE = {"X-Night-Shift": "1"}
TEXT = {"to": "rh@x.com", "subject": "Backend Python & IA", "body": "Sou Ana.\n\nAção é comigo."}


@pytest.fixture
def google():
    return FakeGoogle()


@pytest.fixture
def sessions(paths):
    db.upgrade(paths.db_url)
    engine = db.make_engine(paths.db_url)
    yield db.make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def cv(tmp_path):
    folder = tmp_path / "cv"
    folder.mkdir()
    file = folder / "cv_ana_lima_11234.pdf"
    file.write_bytes(b"%PDF-1.4 cv")
    return file


@pytest.fixture
def panel(sessions, google, cv, tmp_path):
    auth = GmailAuth(tmp_path / "secrets", google.client())
    app = create_app(
        sessions,
        cv_dir=cv.parent,
        gmail=auth,
        sender_name=lambda: "Ana Lima",
        frontend_dir=tmp_path / "sem",
    )
    return TestClient(app, base_url="http://127.0.0.1:8765")


@pytest.fixture
def message(sessions):
    with sessions.begin() as s:
        company = Company(name="Alfa")
        s.add(company)
        s.flush()
        row = Outreach(
            company_id=company.id,
            to_address=TEXT["to"],
            subject=TEXT["subject"],
            body=TEXT["body"],
        )
        s.add(row)
        s.flush()
        return row.id


def post(panel, path, body=None):
    return panel.post(f"/api{path}", json=body or {}, headers=WRITE)


def login(panel, **answer):
    """Do clique em Ligar até a volta do Google; devolve o que foi pedido a ele."""
    assert post(panel, "/gmail/client", {"content": CLIENT}).status_code == 200
    url = post(panel, "/gmail/connect").json()["url"]
    asked = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    back = {"state": asked["state"], "code": "codigo"} | answer
    r = panel.get("/", params=back, follow_redirects=False)
    r = panel.get(r.headers["location"], follow_redirects=False)
    assert r.headers["location"] == "/app/#/perfil"
    return asked


@pytest.fixture
def connected(panel):
    login(panel)
    return panel


def status_of(sessions, message_id):
    with sessions() as s:
        return s.get(Outreach, message_id).status


# ----------------------------------------------------------------------- login


def test_login_uses_pkce_and_keeps_the_token_encrypted(panel, google, tmp_path):
    before = {"configured": False, "connected": False, "email": None, "error": None}
    assert panel.get("/api/gmail").json() == before
    asked = login(panel)
    assert asked["redirect_uri"] == "http://127.0.0.1:8765"
    exchange = google.forms[0]
    digest = hashlib.sha256(exchange["code_verifier"].encode()).digest()
    assert asked["code_challenge"] == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    assert panel.get("/api/gmail").json()["email"] == "eu@gmail.com"
    token = (tmp_path / "secrets" / "gmail_token.bin").read_bytes()
    if sys.platform == "win32":
        assert b"renovacao" not in token
    # Outro início do painel lê o mesmo token.
    assert GmailAuth(tmp_path / "secrets", google.client()).access_token() == "acesso"


def test_login_refuses_a_return_it_did_not_start(panel, google):
    login(panel, state="outro")
    data = panel.get("/api/gmail").json()
    assert not data["connected"] and "não vale mais" in data["error"] and google.forms == []


def test_the_same_return_works_only_once(panel, google):
    state = login(panel)["state"]
    panel.get("/api/gmail/callback", params={"state": state, "code": "x"}, follow_redirects=False)
    assert len([f for f in google.forms if f["grant_type"] == "authorization_code"]) == 1


def test_login_denied_or_with_a_box_unchecked(panel, google):
    login(panel, code="", error="access_denied")
    assert "não autorizou" in panel.get("/api/gmail").json()["error"]
    google.scope = google.scope.split()[0]
    login(panel)
    data = panel.get("/api/gmail").json()
    assert not data["connected"] and "gmail.readonly" in data["error"] and google.revoked


@pytest.mark.parametrize("content", ["", "{}", "[]", '{"web": {"client_id": "a"}}'])
def test_refuses_the_wrong_google_file(panel, content):
    r = post(panel, "/gmail/client", {"content": content})
    assert r.status_code == 422 and "App para computador" in r.json()["detail"]
    assert not panel.get("/api/gmail").json()["configured"]


def test_expired_access_asks_to_connect_again(connected, google, message):
    google.revoked = True
    r = post(connected, f"/messages/{message}/draft")
    assert r.status_code == 502 and "ligue de novo" in r.json()["detail"]
    assert not connected.get("/api/gmail").json()["connected"]


def test_disconnect_revokes_and_erases(connected, google, tmp_path):
    assert not post(connected, "/gmail/disconnect").json()["connected"]
    assert google.revoked and not (tmp_path / "secrets" / "gmail_token.bin").exists()


# ----------------------------------------------------------------------- envio


def test_draft_has_the_cv_and_sends_nothing(connected, google, message, sessions):
    row = post(connected, f"/messages/{message}/draft").json()
    assert row["gmail_draft"] and row["status"] == "draft" and google.sent == []
    [draft] = google.drafts.values()
    mail = draft["mail"]
    assert mail["To"] == "rh@x.com" and mail["Subject"] == TEXT["subject"]
    assert mail["From"] == "Ana Lima <eu@gmail.com>"
    assert mail.get_body().get_content().replace("\r\n", "\n").strip() == TEXT["body"]
    [pdf] = mail.iter_attachments()
    assert pdf.get_filename() == "cv_ana_lima_11234.pdf"
    assert pdf.get_content() == b"%PDF-1.4 cv"
    post(connected, f"/messages/{message}/draft")
    assert len(google.drafts) == 1, "atualiza, não cria outro"


def test_send_goes_once_and_cannot_be_undone(connected, google, message, sessions):
    assert connected.post(f"/api/messages/{message}/send", json=TEXT).status_code == 403
    assert google.sent == []
    row = post(connected, f"/messages/{message}/send", TEXT).json()
    assert row["status"] == "sent" and row["sent_at"] and not row["gmail_draft"]
    assert len(google.sent) == 1 and google.drafts == {}
    assert post(connected, f"/messages/{message}/send", TEXT).status_code == 409
    undo = post(connected, f"/messages/{message}/decision", {"action": "undo"})
    assert undo.status_code == 409 and len(google.sent) == 1


@pytest.mark.parametrize("field", ["to", "subject", "body"])
def test_only_the_text_you_saw_is_sent(connected, google, message, field):
    other = TEXT | {field: "outro@x.com"}
    r = post(connected, f"/messages/{message}/send", other)
    assert r.status_code == 409 and "mudou" in r.json()["detail"]
    assert google.sent == [] and google.drafts == {}


def test_nothing_is_sent_without_the_cv(connected, google, message, cv):
    cv.unlink()
    r = post(connected, f"/messages/{message}/send", TEXT)
    assert r.status_code == 409 and "CV" in r.json()["detail"] and google.sent == []


def test_connection_lost_before_sending(connected, google, message, sessions):
    google.drop = "antes"
    r = post(connected, f"/messages/{message}/send", TEXT)
    assert r.status_code == 409 and "não saiu" in r.json()["detail"]
    assert status_of(sessions, message) is OutreachStatus.DRAFT
    assert post(connected, f"/messages/{message}/send", TEXT).json()["status"] == "sent"
    assert len(google.sent) == 1


def test_connection_lost_after_sending(connected, google, message):
    google.drop = "depois"
    assert post(connected, f"/messages/{message}/send", TEXT).json()["status"] == "sent"
    assert len(google.sent) == 1


def test_never_sends_twice_when_the_result_is_unknown(connected, google, message, sessions):
    google.drop = "depois e continua"
    r = post(connected, f"/messages/{message}/send", TEXT)
    assert r.status_code == 409 and "não sei se saiu" in r.json()["detail"]
    google.drop = None
    assert post(connected, f"/messages/{message}/send", TEXT).json()["status"] == "sent"
    assert len(google.sent) == 1


def test_draft_erased_in_gmail_is_created_again(connected, google, message):
    post(connected, f"/messages/{message}/draft")
    google.drafts.clear()
    assert post(connected, f"/messages/{message}/send", TEXT).json()["status"] == "sent"
    assert len(google.sent) == 1


def test_only_the_send_button_can_send():
    """A permissão do Google deixa enviar; esta é a trava. Novo uso precisa passar por aqui."""
    root = Path(night_shift.__file__).parent
    code = {p.relative_to(root).as_posix(): p.read_text("utf-8") for p in root.rglob("*.py")}

    def users(pattern):
        return sorted(name for name, text in code.items() if re.search(pattern, text))

    assert users(r"drafts/send") == ["adapters/gmail/client.py"]
    assert users(r"\.send_draft\(") == ["application/mailer.py"]
    assert users(r"\bMailer\(") == ["web/gmail_api.py"]
    assert users(r"messages/send") == []
    assert code["web/gmail_api.py"].count("mailer.send(") == 1
    assert "Mailer" not in code["cli.py"] and "gmail" not in code["application/pipeline.py"]


# ------------------------------------------------------------------- respostas


@pytest.fixture
def sent(connected, google, message, monkeypatch):
    monkeypatch.setattr(gmail_api, "CHECK_EVERY", -1)
    post(connected, f"/messages/{message}/send", TEXT)
    [thread] = google.threads
    return thread


def check(panel):
    return post(panel, "/gmail/check").json()


def shown(panel):
    return panel.get("/api/messages?view=enviadas").json()["items"][0]


def test_reply_appears_once(connected, google, sent):
    assert check(connected) == {"replies": 0, "sent": 0, "bounced": 0}
    google.receive(sent, "Bia <bia@x.com>", "Vamos conversar? &amp; traga o CV")
    assert check(connected)["replies"] == 1
    row = shown(connected)
    assert row["status"] == "replied" and row["reply"]["sender"] == "Bia <bia@x.com>"
    assert row["reply"]["text"] == "Vamos conversar? & traga o CV"
    assert check(connected)["replies"] == 0


def test_automatic_reply_and_bounce_do_not_count_as_reply(connected, google, sent):
    google.receive(sent, "rh@x.com", "Recebemos", Auto_Submitted="auto-replied")
    assert check(connected)["replies"] == 0
    row = shown(connected)
    assert row["status"] == "sent" and row["reply"]["kind"] == "auto"
    google.receive(sent, "Mail Delivery <mailer-daemon@googlemail.com>", "Address not found")
    assert check(connected)["bounced"] == 1 and shown(connected)["reply"]["kind"] == "bounce"
    google.receive(sent, "bia@x.com", "Oi")
    google.receive(sent, "rh@x.com", "Fora do escritório", Auto_Submitted="auto-replied")
    assert check(connected)["replies"] == 1
    row = shown(connected)
    assert row["status"] == "replied" and row["reply"]["text"] == "Oi", "a pessoa vale mais"


def test_your_correction_is_kept(connected, google, sent, message):
    google.receive(sent, "x@x.com")
    check(connected)
    post(connected, f"/messages/{message}/decision", {"action": "undo"})
    check(connected)
    assert shown(connected)["status"] == "sent", "não volta sozinha para respondida"


def test_draft_you_sent_from_gmail_is_noticed(connected, google, message, monkeypatch):
    monkeypatch.setattr(gmail_api, "CHECK_EVERY", -1)
    post(connected, f"/messages/{message}/draft")
    assert check(connected)["sent"] == 0
    google.send_from_gmail(next(iter(google.drafts)))
    assert check(connected)["sent"] == 1
    assert shown(connected)["sent_at"]


def test_check_opens_only_our_threads(connected, google, sent):
    google.threads["conversa-pessoal"] = []
    google.calls.clear()
    check(connected)
    gmail = [c for c in google.calls if "gmail/v1" in c]
    assert gmail == [f"GET /gmail/v1/users/me/threads/{sent}"]


def test_check_is_quiet_when_disconnected_or_too_soon(panel, google):
    assert check(panel)["replies"] == 0 and google.calls == []
    login(panel)
    check(panel)
    google.calls.clear()
    assert check(panel)["replies"] == 0 and google.calls == []
