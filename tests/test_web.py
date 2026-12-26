"""O que é do painel todo: endereços antigos, avisos do menu, mercado, prints e desligar."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from night_shift.adapters.storage import db
from night_shift.adapters.storage.funnel import FunnelRepository
from night_shift.adapters.storage.models import (
    Application,
    Company,
    Job,
    Outreach,
    Run,
    Score,
    utcnow,
)
from night_shift.domain.enums import (
    ApplicationStatus,
    Contract,
    Level,
    OutreachStatus,
    RiskLevel,
    RunStatus,
    Source,
)
from night_shift.web.app import MOVED, create_app

WRITE = {"X-Night-Shift": "1"}
S = ApplicationStatus


@pytest.fixture
def sessions(paths):
    db.upgrade(paths.db_url)
    engine = db.make_engine(paths.db_url)
    yield db.make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def make(sessions, tmp_path):
    return lambda **kw: TestClient(create_app(sessions, frontend_dir=tmp_path / "sem", **kw))


@pytest.fixture
def client(make):
    return make()


def add_job(s, ext, *statuses, source=Source.GREENHOUSE, answers=None, **kw):
    job = Job(
        source=source,
        external_id=ext,
        company_name="Fintech X",
        title=f"Vaga {ext}",
        description="d",
        url=f"https://x/{ext}",
        content_hash=ext,
        **kw,
    )
    s.add(job)
    s.flush()
    s.add(Score(job_id=job.id, llm_score=80, red_flags=[]))
    if statuses:
        app = Application(job_id=job.id, risk=RiskLevel.LOW, answers=answers)
        s.add(app)
        for status in statuses:
            app.status = status
        s.flush()
    return job.id


def test_old_addresses_lead_to_the_new_screens(client):
    for old, new in {"/": "/app/", **MOVED}.items():
        r = client.get(old, follow_redirects=False)
        assert r.status_code == 307 and r.headers["location"] == new
    assert client.get("/healthz").json()["ok"] is True


def test_market_median_by_level_and_contract(client, sessions):
    assert client.get("/api/market").json() == {"buckets": [], "jobs": []}
    with sessions.begin() as s:
        for ext, salary in (("a", 6000), ("b", 8000)):
            add_job(s, ext, salary_min=salary, level=Level.PLENO, contract=Contract.CLT)
        add_job(s, "c")
    data = client.get("/api/market").json()
    assert data["buckets"] == [
        {"level": "pleno", "contract": "clt", "count": 2, "median_min": 7000, "median_max": None}
    ]
    assert [j["title"] for j in data["jobs"]] == ["Vaga b", "Vaga a"]


def test_schedule_and_turn_off(client, make):
    assert client.get("/api/system").json() == {"schedule": None, "can_turn_off": False}
    assert client.post("/api/system/off", headers=WRITE).status_code == 404
    calls = []
    live = make(
        schedule_status=lambda: "desligada", on_turn_off=lambda: calls.append(1) or ["busca parada"]
    )
    assert live.get("/api/system").json() == {"schedule": "desligada", "can_turn_off": True}
    assert live.post("/api/system/off").status_code == 403 and calls == []
    assert live.post("/api/system/off", headers=WRITE).json() == {"report": ["busca parada"]}
    assert calls == [1]


def test_menu_counts_what_needs_you(client, sessions):
    assert client.get("/api/pending").json() == {"applications": 0, "messages": 0}
    old = utcnow() - timedelta(days=10)
    with sessions.begin() as s:
        ids = {
            "quieta": add_job(s, "quieta", S.APPLIED_MANUAL),
            "de hoje": add_job(s, "de hoje", S.APPLIED_MANUAL),
            "respondida": add_job(s, "respondida", S.APPLIED_MANUAL, S.REPLIED),
            "vence hoje": add_job(s, "vence hoje", S.INTERVIEW),
            "futura": add_job(s, "futura", S.APPLIED_MANUAL),
        }
        apps = {a.job_id: a for a in s.scalars(select(Application))}
        for name in ("quieta", "respondida", "futura"):
            for event in apps[ids[name]].events:
                event.at = old
        for name, days in (("vence hoje", 0), ("futura", 3)):
            app = apps[ids[name]]
            app.next_action, app.next_action_on = "ligar", date.today() + timedelta(days=days)
        company = Company(name="Y")
        s.add(company)
        s.flush()
        for to in ("a@y.com", None):
            s.add(Outreach(company_id=company.id, to_address=to, subject="s", body="b"))
    assert client.get("/api/pending").json() == {"applications": 2, "messages": 1}
    with sessions() as s:
        assert FunnelRepository(s).needing_you(date.today() + timedelta(days=3)) == 3


def test_board_splits_by_source_and_counts_messages(client, sessions):
    with sessions.begin() as s:
        add_job(s, "a", S.APPLIED_MANUAL, S.REPLIED)
        add_job(s, "b", S.APPLIED_MANUAL, source=Source.GUPY)
        company = Company(name="Y")
        s.add(company)
        s.flush()
        for status in (OutreachStatus.SENT, OutreachStatus.REPLIED, OutreachStatus.DRAFT):
            s.add(Outreach(company_id=company.id, subject="s", body="b", status=status))
    data = client.get("/api/board").json()
    assert data["sources"] == [
        {"source": "greenhouse", "reached": [1, 1, 0, 0]},
        {"source": "gupy", "reached": [1, 0, 0, 0]},
    ]
    assert (data["messages_sent"], data["messages_replied"]) == (2, 1)


def test_closed_jobs_can_still_be_marked_as_sent(client, sessions):
    with sessions.begin() as s:
        closed = add_job(s, "a", closed_at=utcnow())
        add_job(s, "b")

    def view(name):
        data = client.get("/api/desk", params={"view": name}).json()
        return [j["id"] for j in data["jobs"]], data["counts"]["fechadas"]

    assert view("fechadas") == ([closed], 1)
    client.post(f"/api/jobs/{closed}/decision", json={"action": "applied"}, headers=WRITE)
    assert view("fechadas") == ([], 0) and view("aplicadas")[0] == [closed]


def test_assisted_apply_and_screenshots_only_from_their_folder(make, sessions, tmp_path):
    shots = tmp_path / "shots"
    shots.mkdir()
    (shots / "ok.png").write_bytes(b"\x89PNG")
    (tmp_path / "fora.png").write_bytes(b"\x89PNG")
    apply = {
        "filled": ["Nome", "E-mail"],
        "resume_attached": True,
        "unanswered_required": ["CPF"],
        "captcha": "recaptcha",
        "filled_shot": str(shots / "ok.png"),
        "confirmed_shot": str(tmp_path / "fora.png"),
    }
    with sessions.begin() as s:
        answers = {"apply": apply, "letter_subject": "Candidatura"}
        job = add_job(s, "a", S.AUTO_APPLIED, answers=answers)
        plain = add_job(s, "b")
    client = make(shots_dir=shots)
    detail = client.get(f"/api/jobs/{job}").json()
    assert detail["letter_subject"] == "Candidatura"
    assert detail["apply"] == {
        "sent": True,
        "filled": 2,
        "resume_attached": True,
        "unanswered": 1,
        "captcha": "recaptcha",
        "shots": ["preenchido", "confirmado"],
    }
    assert client.get(f"/api/jobs/{plain}").json()["apply"] is None
    assert client.get(f"/api/jobs/{job}/shot/preenchido").status_code == 200
    assert client.get(f"/api/jobs/{job}/shot/confirmado").status_code == 404, "fora da pasta"
    assert client.get(f"/api/jobs/{job}/shot/qualquer").status_code == 422
    assert client.get(f"/api/jobs/{plain}/shot/preenchido").status_code == 404


def test_engine_shows_progress_and_only_logs_from_its_folder(make, sessions, tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "run.log").write_text("02:00 coleta\n02:03 nota\n", encoding="utf-8")
    (tmp_path / "fora.log").write_text("segredo", encoding="utf-8")
    with sessions.begin() as s:
        run = Run(
            stats={"collected": 900},
            errors=[],
            stage="nota",
            current_item="[5/30] Backend",
            budget_ends_at=utcnow() + timedelta(minutes=90),
            log_path=str(logs / "run.log"),
        )
        s.add(run)
    client = make(logs_dir=logs)
    data = client.get("/api/engine").json()
    assert data["running"] and data["item"] == "[5/30] Backend"
    states = {st["label"]: st["state"] for st in data["stages"]}
    assert states["Coleta"] == "done" and states["Nota do LLM"] == "active"
    assert data["log"] == ["02:00 coleta", "02:03 nota"]
    assert data["remaining"] in ("1h29min", "1h30min")
    with sessions.begin() as s:
        row = s.scalars(select(Run)).one()
        row.status, row.finished_at = RunStatus.SUCCESS, utcnow()
        row.log_path = str(tmp_path / "fora.log")
    data = client.get("/api/engine").json()
    assert not data["running"] and data["log"] == [] and data["remaining"] is None
