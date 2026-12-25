import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from night_shift.adapters.storage import db
from night_shift.adapters.storage.models import (
    Application,
    ApplicationEvent,
    Company,
    Job,
    Outreach,
    Score,
)
from night_shift.domain.enums import ApplicationStatus, RiskLevel, Source
from night_shift.web.app import create_app

WRITE = {"X-Night-Shift": "1"}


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
    """Uma candidatura, uma na fila, uma cortada pelo filtro e outra empresa vazia."""
    with sessions.begin() as s:
        c = Company(name="Itaú", sector="banco_digital")
        s.add_all([c, Company(name="Nubank", sector="fintech")])
        s.flush()
        out = {"company": c.id}
        for ext, status, reason in (
            ("enviada", ApplicationStatus.AUTO_APPLIED, None),
            ("fila", ApplicationStatus.QUEUED, None),
            ("cortada", None, "presencial fora de SP"),
        ):
            job = Job(
                source=Source.GREENHOUSE,
                external_id=ext,
                company_id=c.id,
                company_name="Itaú",
                title=f"Vaga {ext}",
                description="Python",
                url=f"https://example.com/{ext}",
                content_hash=ext,
            )
            s.add(job)
            s.flush()
            s.add(Score(job_id=job.id, llm_score=80 if not reason else None, filter_reason=reason))
            if status:
                s.add(Application(job_id=job.id, status=status, risk=RiskLevel.LOW))
            out[ext] = job.id
        s.add(Outreach(company_id=c.id, subject="Backend Python", body="Texto"))
    return out


def cards(client):
    return {
        c["key"]: [x["job_id"] for x in c["cards"]]
        for c in client.get("/api/board").json()["columns"]
    }


def test_board_moves_and_keeps_history(client, ids):
    job = ids["enviada"]
    assert cards(client)["aplicadas"] == [job]
    r = client.post(f"/api/jobs/{job}/stage", json={"to": "entrevista"}, headers=WRITE)
    assert r.json()["stage"] == "entrevista"
    assert [e["status"] for e in r.json()["events"]][-1] == "interview"
    assert cards(client)["entrevista"] == [job]
    client.post(f"/api/jobs/{job}/stage", json={"to": "recusadas"}, headers=WRITE)
    # Recusada depois da entrevista continua contando como entrevista.
    assert [s["reached"] for s in client.get("/api/board").json()["steps"]] == [1, 1, 1, 0]


def test_undo_leaves_no_trace(client, ids, sessions):
    job = ids["enviada"]
    client.post(f"/api/jobs/{job}/stage", json={"to": "proposta"}, headers=WRITE)
    undo = f"/api/jobs/{job}/stage/undo"
    assert client.post(undo, json={"to": "resposta"}, headers=WRITE).status_code == 409
    r = client.post(undo, json={"to": "aplicadas"}, headers=WRITE).json()
    assert (r["stage"], [e["status"] for e in r["events"]]) == ("aplicadas", ["auto_applied"])
    assert [s["reached"] for s in client.get("/api/board").json()["steps"]] == [1, 0, 0, 0]
    with sessions() as s:
        assert s.scalar(select(func.count(ApplicationEvent.id))) == 2  # a outra é a da fila
    # Sem mudança para desfazer.
    assert client.post(undo, json={"to": "aplicadas"}, headers=WRITE).status_code == 409


def test_dropping_on_same_stage_changes_nothing(client, ids, sessions):
    def snapshot():
        with sessions() as s:
            return s.scalar(select(func.count(ApplicationEvent.id))), s.scalar(
                select(Application.status).where(Application.job_id == ids["enviada"])
            )

    before = snapshot()
    client.post(f"/api/jobs/{ids['enviada']}/stage", json={"to": "aplicadas"}, headers=WRITE)
    assert snapshot() == before


def test_only_sent_applications_are_tracked(client, ids):
    for name in ("fila", "cortada"):
        r = client.post(f"/api/jobs/{ids[name]}/stage", json={"to": "proposta"}, headers=WRITE)
        assert r.status_code == 404
    assert client.get("/api/jobs/9999/tracking").status_code == 404
    bad = client.post(f"/api/jobs/{ids['enviada']}/stage", json={"to": "x"}, headers=WRITE)
    assert bad.status_code == 422


def test_next_action_saves_and_clears(client, ids):
    url = f"/api/jobs/{ids['enviada']}/next"
    r = client.post(url, json={"text": " Mandar o teste ", "on": "2026-12-28"}, headers=WRITE)
    assert (r.json()["next_action"], r.json()["next_action_on"]) == ("Mandar o teste", "2026-12-28")
    card = client.get("/api/board").json()["columns"][0]["cards"][0]
    assert card["next_action_on"] == "2026-12-28"
    r = client.post(url, json={"text": "", "on": "2026-12-28"}, headers=WRITE)
    assert (r.json()["next_action"], r.json()["next_action_on"]) == (None, None)


def test_notes_belong_to_their_job(client, ids):
    base = f"/api/jobs/{ids['enviada']}/notes"
    assert client.post(base, json={"text": "  "}, headers=WRITE).status_code == 422
    note = client.post(base, json={"text": "Falei com o RH"}, headers=WRITE).json()["notes"][0]
    assert client.post(f"{base}/999/delete", headers=WRITE).status_code == 404
    assert client.post(f"{base}/{note['id']}/delete", headers=WRITE).json()["notes"] == []


def test_writes_need_the_app_header(client, ids):
    for path, body in (("stage", {"to": "resposta"}), ("notes", {"text": "x"}), ("next", {})):
        assert client.post(f"/api/jobs/{ids['enviada']}/{path}", json=body).status_code == 403
    assert client.post(f"/api/jobs/{ids['enviada']}/notes/1/delete").status_code == 403


def test_companies_count_only_what_matters(client, ids):
    rows = client.get("/api/companies").json()
    assert [r["name"] for r in rows] == ["Itaú", "Nubank"]
    assert (rows[0]["open_jobs"], rows[0]["applications"], rows[0]["messages"]) == (2, 1, 1)
    assert [r["name"] for r in client.get("/api/companies?q=itau").json()] == ["Itaú"]


def test_company_page_joins_jobs_and_messages(client, ids):
    c = client.get(f"/api/companies/{ids['company']}").json()
    assert {j["title"] for j in c["jobs"]} == {"Vaga enviada", "Vaga fila"}
    assert [m["subject"] for m in c["messages"]] == ["Backend Python"]
    assert client.get("/api/companies/999").status_code == 404
