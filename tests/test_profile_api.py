import pytest
import yaml
from fastapi.testclient import TestClient

from night_shift.adapters.storage import db
from night_shift.adapters.storage.models import Application, Job, Run, Score, utcnow
from night_shift.config import load_profile
from night_shift.domain.enums import ApplicationStatus, RiskLevel, RunStatus, Source
from night_shift.web.app import create_app

WRITE = {"X-Night-Shift": "1"}
PROFILE = """\
name: Ana Lima   # meu nome
email: ana@example.com
preferences:
  levels: [pleno, junior]   # ordem importa
  locations: [São Paulo]
  salary:
    pleno:
      clt_min: 6000   # bruto
  keywords: [python]
  blocked_keywords: [php]
  stack_levels:
    java: [junior]
    go: [senior]
outreach:
  signature: Ana
  email_template: |
    Sou Ana.

    Atenciosamente,
"""


@pytest.fixture
def sessions(paths):
    db.upgrade(paths.db_url)
    engine = db.make_engine(paths.db_url)
    yield db.make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def profile(tmp_path):
    file = tmp_path / "cfg" / "profile.yaml"
    file.parent.mkdir()
    file.write_text(PROFILE, encoding="utf-8")
    return file


@pytest.fixture
def client(sessions, tmp_path, profile):
    cv_dir = tmp_path / "cv"
    cv_dir.mkdir()
    (cv_dir / "segredo.txt").write_text("x")
    (cv_dir / "cv.pdf").write_bytes(b"%PDF")
    return TestClient(
        create_app(
            sessions, cv_dir=cv_dir, profile_file=profile, frontend_dir=tmp_path / "sem-front"
        )
    )


def prefs(client, **changes):
    return {**client.get("/api/profile").json()["preferences"], **changes}


def known(p):
    """Só os tipos de vaga que a tela conhece, como o front manda."""
    return {**p, "stack_levels": {k: v for k, v in p["stack_levels"].items() if k != "go"}}


def save(client, body):
    return client.post("/api/profile/preferences", json=known(body), headers=WRITE)


def test_saving_keeps_comments_and_everything_else(client, profile):
    body = prefs(client, locations=["São Paulo", " Osasco ", "osasco", ""])
    body["salary"]["pleno"]["clt_min"] = 7000
    assert save(client, body).status_code == 200
    text = profile.read_text(encoding="utf-8")
    for kept in (
        "# meu nome",
        "# ordem importa",
        "clt_min: 7000",
        "# bruto",
        "    Atenciosamente,",
    ):
        assert kept in text
    assert "locations: [São Paulo, Osasco]" in text
    data, before = yaml.safe_load(text), yaml.safe_load(PROFILE)
    assert data["outreach"] == before["outreach"]
    assert data["preferences"]["stack_levels"]["go"] == ["senior"]
    # O que você não mudou não aparece no arquivo só porque tem valor padrão.
    assert "title_keywords" not in text and "gupy_search_terms" not in text
    assert profile.with_name("profile.bak.yaml").read_text(encoding="utf-8") == PROFILE


def test_saving_the_same_does_not_touch_the_file(client, profile):
    assert save(client, prefs(client)).json()["cut"] == 0
    assert profile.read_text(encoding="utf-8") == PROFILE
    assert not profile.with_name("profile.bak.yaml").exists()


def test_removing_a_salary_removes_it(client, profile):
    assert save(client, prefs(client, salary={"junior": {"clt_min": 3500}})).status_code == 200
    saved = load_profile(profile).preferences.salary
    assert {k: v.clt_min for k, v in saved.items()} == {"junior": 3500}


@pytest.mark.parametrize(
    "change",
    [
        {"levels": []},
        {"levels": ["estagio"]},
        {"title_keywords": [" "]},
        {"salary": {"pleno": {"clt_min": 0}}},
        {"stack_levels": {"cobol": ["junior"]}},
    ],
)
def test_bad_preferences_change_nothing(client, profile, change):
    assert save(client, prefs(client, **change)).status_code == 422
    assert profile.read_text(encoding="utf-8") == PROFILE


def test_only_the_app_can_save(client, profile):
    r = client.post("/api/profile/preferences", json=known(prefs(client, levels=["senior"])))
    assert r.status_code == 403
    assert profile.read_text(encoding="utf-8") == PROFILE


def test_broken_profile_says_so(client, profile):
    profile.write_text("name: [", encoding="utf-8")
    r = client.get("/api/profile")
    assert r.status_code == 500 and "profile.yaml" in r.json()["detail"]


def add_job(s, title, score=None, reason=None, status=None, **kw):
    job = Job(
        source=Source.GREENHOUSE,
        external_id=title,
        company_name="X",
        title=title,
        description="python",
        url="https://example.com",
        content_hash=title,
        **kw,
    )
    s.add(job)
    s.flush()
    s.add(Score(job_id=job.id, llm_score=score, filter_reason=reason))
    if status:
        s.add(Application(job_id=job.id, status=status, risk=RiskLevel.LOW))
    return job.id


def test_new_filter_applies_to_open_undecided_jobs_only(client, sessions):
    with sessions.begin() as s:
        php = add_job(s, "Backend PHP", reason="título bloqueado: php")
        off = add_job(s, "Backend Python", reason="página da empresa desativada")
        java = add_job(s, "Backend Java", score=80, status=ApplicationStatus.QUEUED)
        sent = add_job(s, "Developer Java", score=90, status=ApplicationStatus.APPLIED_MANUAL)
        closed = add_job(s, "Engineer Java", score=70, closed_at=utcnow())
    r = save(client, prefs(client, blocked_keywords=["java"])).json()
    assert (r["back"], r["cut"]) == (1, 1)
    with sessions() as s:
        reasons = {
            i: s.query(Score).filter_by(job_id=i).one().filter_reason
            for i in (php, off, java, sent, closed)
        }
        assert reasons == {
            php: None,
            off: "página da empresa desativada",
            java: "título bloqueado: java",
            sent: None,
            closed: None,
        }
        # A nota fica: voltando atrás, não gasta o plano de novo.
        assert s.query(Score).filter_by(job_id=java).one().llm_score == 80


def test_failed_write_keeps_the_old_filter(client, sessions, monkeypatch):
    with sessions.begin() as s:
        java = add_job(s, "Backend Java", score=80)

    def fail(*a):
        raise OSError("disco cheio")

    monkeypatch.setattr("night_shift.web.profile_api.save_preferences", fail)
    assert save(client, prefs(client, blocked_keywords=["java"])).status_code == 500
    with sessions() as s:
        assert s.query(Score).filter_by(job_id=java).one().filter_reason is None


def test_answers_list_topics_and_specific(client):
    client.post(
        "/api/answers",
        json={"key": "q:conhece kafka", "label": "Conhece Kafka?", "value": "Sim"},
        headers=WRITE,
    )
    client.post("/api/answers", json={"key": "sponsorship", "value": "nao"}, headers=WRITE)
    data = client.get("/api/answers").json()
    topic = next(t for t in data["topics"] if t["key"] == "sponsorship")
    assert topic["value"] == "nao" and [o["value"] for o in topic["options"]] == ["sim", "nao"]
    assert data["specific"] == [
        {"key": "q:conhece kafka", "label": "Conhece Kafka?", "value": "Sim"}
    ]


def test_cv_serves_only_pdfs_of_the_folder(client):
    assert client.get("/api/profile/cv/cv.pdf").content == b"%PDF"
    for bad in ("segredo.txt", "nada.pdf", "..%5C..%5Cprofile.pdf", "%2e%2e%2fx.pdf"):
        assert client.get(f"/api/profile/cv/{bad}").status_code == 404


def test_engine_shows_history(client, sessions):
    assert client.get("/api/engine").json()["history"] == []
    with sessions.begin() as s:
        s.add(
            Run(
                status=RunStatus.FAILED,
                stage="nota",
                stats={"new": 3},
                errors=["sem login"],
                finished_at=utcnow(),
            )
        )
    data = client.get("/api/engine").json()
    assert not data["running"]
    assert data["history"][0]["counters"] == {"novas": 3}
    assert data["history"][0]["errors"] == ["sem login"]
