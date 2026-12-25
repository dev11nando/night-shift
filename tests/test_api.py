import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from night_shift.adapters.questions import Question
from night_shift.adapters.storage import db
from night_shift.adapters.storage.answers import AnswersRepository
from night_shift.adapters.storage.models import Company, Job, Score, utcnow
from night_shift.domain.candidate import Candidate
from night_shift.domain.enums import Source
from night_shift.ports import SourceError
from night_shift.web.app import create_app
from night_shift.web.frontend import ensure_built, is_stale

WRITE = {"X-Night-Shift": "1"}
QUESTIONS = [
    Question("Nome", True, "input_text"),
    Question("CPF", True, "input_text"),
    Question("Currículo/CV", True, "input_file"),
    Question("Qual sua experiência com Kafka?", True, "input_text"),
    Question("Possui parentesco com alguém?", True, "multi_value_single_select", ["Sim", "Não"]),
]


@pytest.fixture
def sessions(paths):
    db.upgrade(paths.db_url)
    engine = db.make_engine(paths.db_url)
    yield db.make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def cv_dir(tmp_path):
    folder = tmp_path / "cv"
    folder.mkdir()
    (folder / "cv_x.pdf").write_bytes(b"%PDF-1.4 x")
    return folder


def candidate(pdf: Path, bank: dict) -> Candidate:
    return Candidate("Ana", "Lima", "a@x.com", None, None, None, None, None, pdf, None, bank=bank)


@pytest.fixture
def make_client(sessions, cv_dir, tmp_path):
    def make(pdf=None, questions=lambda slug, ext: QUESTIONS, **kw):
        return TestClient(
            create_app(
                sessions,
                cv_dir=cv_dir,
                make_candidate=lambda bank, job: candidate(pdf or cv_dir / "cv_x.pdf", bank),
                form_questions=questions,
                frontend_dir=tmp_path / "sem-front",
                **kw,
            )
        )

    return make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def ids(sessions):
    def add(s, ext, title, score, source=Source.GREENHOUSE, **kw):
        job = Job(
            source=source,
            external_id=ext,
            company=company if source is Source.GREENHOUSE else None,
            company_name="Fintech X",
            title=title,
            description="Python",
            url=f"https://example.com/{ext}",
            content_hash=ext,
            **kw,
        )
        s.add(job)
        s.flush()
        s.add(Score(job_id=job.id, llm_score=score, rationale="motivo", red_flags=["inglês"]))
        return job.id

    with sessions.begin() as s:
        company = Company(name="Fintech X", ats="greenhouse", ats_slug="x")
        s.add(company)
        return {
            "top": add(s, "a", "Backend Python", 90, stack="python"),
            "low": add(s, "b", "Java júnior", 60, stack="java"),
            "gupy": add(s, "c", "Gupy Python", 70, Source.GUPY, stack="python"),
            "waiting": add(s, "d", "Sem nota", None),
            "link": add(s, "e", "Só link", None, Source.INHIRE),
            "closed": add(s, "f", "Fechada", 99, closed_at=utcnow()),
        }


def listed(client, **params):
    return [j["id"] for j in client.get("/api/desk", params=params).json()["jobs"]]


def decide(client, job_id, action, until=None, headers=WRITE):
    body = {"action": action, "until": until}
    return client.post(f"/api/jobs/{job_id}/decision", json=body, headers=headers)


def in_days(n):
    return (datetime.now(UTC) + timedelta(days=n)).isoformat()


def test_desk_lists_filters_and_counts(client, ids):
    assert listed(client) == [ids["top"], ids["gupy"], ids["low"]]
    assert listed(client, stack="java") == [ids["low"]]
    assert listed(client, q="gupy") == [ids["gupy"]]
    assert listed(client, view="conferir") == [ids["link"]]
    counts = client.get("/api/desk").json()["counts"]
    assert counts["fila"] == 3 and counts["conferir"] == 1
    assert counts["awaiting_score"] == 1, "só a que o LLM ainda vai avaliar"
    assert client.get("/api/desk", params={"view": "x"}).status_code == 422


def test_decisions_move_between_views_and_undo(client, ids):
    assert decide(client, ids["top"], "applied").json()["aplicadas"] == 1
    decide(client, ids["low"], "discard")
    assert listed(client) == [ids["gupy"]]
    assert listed(client, view="aplicadas") == [ids["top"]]
    assert listed(client, view="descartadas") == [ids["low"]]
    assert client.get(f"/api/jobs/{ids['top']}").json()["applied_at"].endswith("+00:00")
    decide(client, ids["top"], "undo")
    assert ids["top"] in listed(client)
    assert decide(client, 999, "discard").status_code == 404


def test_snoozed_job_leaves_both_panels_and_comes_back(client, sessions, ids):
    assert decide(client, ids["top"], "snooze", in_days(2)).json()["adiadas"] == 1
    decide(client, ids["link"], "snooze", in_days(1))
    assert ids["top"] not in listed(client)
    assert listed(client, view="conferir") == []
    assert listed(client, view="adiadas") == [ids["link"], ids["top"]]
    assert "Backend Python" not in client.get("/fila").text
    with sessions.begin() as s:
        s.get(Job, ids["top"]).snoozed_until = utcnow() - timedelta(minutes=1)
    assert listed(client)[0] == ids["top"], "volta sozinha"
    decide(client, ids["link"], "undo")
    assert listed(client, view="adiadas") == []


def test_snooze_keeps_the_instant_of_another_timezone(client, sessions, ids):
    local = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
    offset = local.astimezone(datetime.now().astimezone().tzinfo)
    decide(client, ids["top"], "snooze", offset.isoformat())
    with sessions() as s:
        assert s.get(Job, ids["top"]).snoozed_until == local.replace(tzinfo=None)


@pytest.mark.parametrize("until", [None, in_days(-1), in_days(91), "2027-01-10T08:00:00"])
def test_snooze_needs_a_sane_future_date(client, ids, until):
    assert decide(client, ids["top"], "snooze", until).status_code == 422


def test_writes_need_the_app_header_and_a_local_host(client, sessions, ids):
    assert decide(client, ids["top"], "discard", headers={}).status_code == 403
    for path in ("/api/answers", "/api/run/start", "/api/run/stop"):
        body = {"key": "relative", "value": "nao"}
        assert client.post(path, json=body).status_code == 403
    assert ids["top"] in listed(client)
    # DNS rebinding: um domínio de fora apontado para 127.0.0.1.
    evil = {"Host": "evil.example"}
    assert client.get("/api/desk", headers=evil).status_code == 400
    assert client.get("/respostas", headers=evil).status_code == 400
    assert "access-control-allow-origin" not in client.get("/api/desk").headers


@pytest.mark.parametrize("path", ["/api/jobs/{}/decision", "/jobs/{}/discard"])
def test_data_is_saved_before_the_answer_goes_out(sessions, ids, path):
    """Se a gravação falha, a tela precisa saber: nunca 200 antes do commit."""

    def broken(session):
        raise RuntimeError("disco cheio")

    client = TestClient(create_app(sessions), raise_server_exceptions=False)
    event.listen(sessions.class_, "before_commit", broken)
    try:
        r = client.post(
            path.format(ids["top"]),
            json={"action": "discard"},
            headers=WRITE | {"HX-Request": "true"},
        )
    finally:
        event.remove(sessions.class_, "before_commit", broken)
    assert r.status_code == 500


def test_detail_and_cv(client, make_client, ids, tmp_path):
    job = client.get(f"/api/jobs/{ids['top']}").json()
    assert job["cv_name"] == "cv_x.pdf" and job["has_form"] and job["red_flags"] == ["inglês"]
    assert not client.get(f"/api/jobs/{ids['gupy']}").json()["has_form"]
    pdf = client.get(f"/api/jobs/{ids['top']}/cv")
    assert pdf.content.startswith(b"%PDF") and "inline" in pdf.headers["content-disposition"]
    outside = tmp_path / "fora.pdf"
    outside.write_bytes(b"%PDF")
    other = make_client(pdf=outside)
    assert other.get(f"/api/jobs/{ids['top']}/cv").status_code == 404
    assert client.get("/api/jobs/999").status_code == 404


def test_form_answers_and_learning(client, sessions, ids):
    url = f"/api/jobs/{ids['top']}/form"
    rows = {r["label"]: r for r in client.get(url).json()}
    assert rows["Nome"]["value"] == "Ana Lima"
    assert rows["CPF"]["kind"] == "sensitive" and rows["CPF"]["value"] is None
    assert rows["Currículo/CV"]["kind"] == "file"

    def save(row, value):
        body = {k: row[k] or "" for k in ("key", "label", "topic")} | {"value": value}
        return client.post("/api/answers", json=body, headers=WRITE)

    assert save(rows["Qual sua experiência com Kafka?"], "Conceitual").status_code == 200
    save(rows["Possui parentesco com alguém?"], "Não")
    assert {r["kind"] for r in client.get(url).json()} == {"ok", "sensitive", "file"}
    assert save(rows["CPF"], "123").status_code == 422
    # Sem o rótulo, a própria chave denuncia a pergunta pessoal.
    assert save({"key": "q:cpf", "label": "", "topic": ""}, "123").status_code == 422
    with sessions() as s:
        assert not any("cpf" in k for k in AnswersRepository(s).bank())


def test_form_unavailable(client, make_client, ids):
    assert client.get(f"/api/jobs/{ids['gupy']}/form").status_code == 404

    def down(slug, ext):
        raise SourceError("fora do ar")

    r = make_client(questions=down).get(f"/api/jobs/{ids['top']}/form")
    assert r.status_code == 502 and "fora do ar" in r.json()["detail"]


def test_run_start_and_stop(client, make_client):
    state = client.get("/api/run").json()
    assert state["id"] is None and not state["running"] and not state["can_start"]
    assert client.post("/api/run/start", headers=WRITE).status_code == 404
    calls = []
    live = make_client(start_run=lambda: "Busca iniciada", request_stop=lambda: calls.append(1))
    assert live.post("/api/run/start", headers=WRITE).json()["message"] == "Busca iniciada"
    live.post("/api/run/stop", headers=WRITE)
    assert calls == [1]


# ------------------------------------------------------------- front compilado


def test_app_page_with_and_without_build(client, sessions, tmp_path):
    missing = client.get("/app")
    assert missing.status_code == 503 and "Node" in missing.text
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<p>mesa</p>")
    built = TestClient(create_app(sessions, frontend_dir=dist))
    assert "mesa" in built.get("/app").text


@pytest.fixture
def source(tmp_path):
    src = tmp_path / "frontend"
    (src / "src").mkdir(parents=True)
    for name in ("package.json", "package-lock.json", "src/main.tsx"):
        (src / name).write_text("{}")
    return src


def test_front_is_built_only_when_the_source_changed(source, tmp_path):
    dist, calls = tmp_path / "dist", []

    def run(args, cwd):
        calls.append(args[1])
        if args[1] == "run":
            dist.mkdir(exist_ok=True)
            (dist / "index.html").write_text("ok")

    assert ensure_built(source, dist, lambda: "npm", run) == "Mesa compilada."
    assert calls == ["ci", "run"]
    assert ensure_built(source, dist, lambda: "npm", run) is None
    later = (dist / "index.html").stat().st_mtime + 10
    os.utime(source / "src" / "main.tsx", (later, later))
    assert is_stale(source, dist)


def test_front_problems_never_stop_the_panel(source, tmp_path):
    def fail(args, cwd):
        raise OSError("quebrou")

    assert "Node" in ensure_built(source, tmp_path / "d", lambda: None, fail)
    assert "quebrou" in ensure_built(source, tmp_path / "d", lambda: "npm", fail)
