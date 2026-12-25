from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from night_shift.adapters.storage import db
from night_shift.adapters.storage.models import Company, Outreach, utcnow
from night_shift.domain.enums import OutreachStatus
from night_shift.web.app import create_app

WRITE = {"X-Night-Shift": "1"}
TEXT = {"to": "rh@x.com", "subject": "Backend Python", "body": "Sou Ana."}


@pytest.fixture
def sessions(paths):
    db.upgrade(paths.db_url)
    engine = db.make_engine(paths.db_url)
    yield db.make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def client(sessions, tmp_path):
    return TestClient(create_app(sessions, frontend_dir=tmp_path / "sem-front"))


@pytest.fixture
def ids(sessions):
    with sessions.begin() as s:
        a = Company(
            name="Alfa", outreach_contact="rh@x.com", contact_source_url="https://x.com/contato"
        )
        b = Company(name="Beta")
        s.add_all([a, b])
        s.flush()
        ready = Outreach(company_id=a.id, to_address="rh@x.com", subject="Oi", body="Texto")
        blank = Outreach(company_id=b.id, subject="Oi", body="Texto")
        s.add_all([ready, blank])
        s.flush()
        return {"ready": ready.id, "blank": blank.id, "alfa": a.id}


def decide(client, message_id, action):
    return client.post(
        f"/api/messages/{message_id}/decision", json={"action": action}, headers=WRITE
    )


def listed(client, view):
    return [m["id"] for m in client.get(f"/api/messages?view={view}").json()["items"]]


def test_views_split_by_address(client, ids):
    assert listed(client, "prontas") == [ids["ready"]]
    assert listed(client, "sem-email") == [ids["blank"]]
    data = client.get("/api/messages").json()
    assert data["counts"] == {"prontas": 1, "sem-email": 1, "enviadas": 0, "descartadas": 0}
    assert data["items"][0]["contact_source"] == "https://x.com/contato"


def test_edit_saves_and_moves_to_ready(client, ids):
    r = client.post(f"/api/messages/{ids['blank']}", json=TEXT, headers=WRITE)
    assert (r.json()["to"], r.json()["body"]) == ("rh@x.com", "Sou Ana.")
    assert len(listed(client, "prontas")) == 2
    # Endereço trocado por você não é mais o publicado pela empresa.
    r = client.post(
        f"/api/messages/{ids['ready']}", json={**TEXT, "to": "ana@x.com"}, headers=WRITE
    )
    assert r.json()["contact_source"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"to": "sem arroba"},
        {"to": "a@x.com, b@x.com"},
        {"subject": "Oi\nBcc: outro@x.com"},
        {"subject": " "},
        {"body": ""},
    ],
)
def test_bad_text_is_refused(client, ids, change):
    r = client.post(f"/api/messages/{ids['ready']}", json={**TEXT, **change}, headers=WRITE)
    assert r.status_code == 422
    assert client.get("/api/messages").json()["items"][0]["body"] == "Texto"


def test_sent_message_is_frozen(client, ids):
    assert decide(client, ids["ready"], "sent").json()["status"] == "sent"
    assert decide(client, ids["ready"], "sent").status_code == 409
    r = client.post(f"/api/messages/{ids['ready']}", json=TEXT, headers=WRITE)
    assert r.status_code == 409


def test_undo_goes_one_step_back(client, ids):
    sent_at = decide(client, ids["ready"], "sent").json()["sent_at"]
    assert decide(client, ids["ready"], "replied").json()["status"] == "replied"
    r = decide(client, ids["ready"], "undo").json()
    assert (r["status"], r["sent_at"]) == ("sent", sent_at)
    r = decide(client, ids["ready"], "undo").json()
    assert (r["status"], r["sent_at"]) == ("draft", None)


def test_undo_keeps_the_previous_contact_date(client, ids, sessions):
    """Senão a empresa receberia outra mensagem antes dos 60 dias."""
    before = utcnow() - timedelta(days=5)
    with sessions.begin() as s:
        s.add(
            Outreach(
                company_id=ids["alfa"],
                subject="a",
                body="b",
                status=OutreachStatus.SENT,
                sent_at=before,
            )
        )
    decide(client, ids["ready"], "discard")
    decide(client, ids["ready"], "undo")
    with sessions() as s:
        assert s.get(Company, ids["alfa"]).last_contacted_at.date() == before.date()


def test_only_the_app_writes(client, ids):
    assert client.post(f"/api/messages/{ids['ready']}", json=TEXT).status_code == 403
    url = f"/api/messages/{ids['ready']}/decision"
    assert client.post(url, json={"action": "sent"}).status_code == 403
    assert decide(client, 999, "sent").status_code == 404
