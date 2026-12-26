"""Material de entrevista e contatos do LinkedIn."""

import threading
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from night_shift.adapters.storage import db
from night_shift.adapters.storage.models import Company, Contact, Job
from night_shift.application.interview import (
    DraftQuestion,
    DraftTopic,
    InterviewDraft,
    InterviewError,
    build_prep,
    cv_items,
    interview_prompt,
)
from night_shift.domain.connections import parse_connections, same_employer
from night_shift.domain.enums import Source
from night_shift.domain.job import JobPosting
from night_shift.ports import LLMUnavailable
from night_shift.web.app import create_app
from tests.test_cv import CV

WRITE = {"X-Night-Shift": "1"}
JOB = JobPosting(
    source=Source.GREENHOUSE,
    external_id="1",
    company_name="Fintech X",
    title="Backend",
    description="Python e Kafka.",
    url="https://x/1",
)
DRAFT = InterviewDraft(
    focus=" Backend com filas. ",
    topics=[
        DraftTopic(name="Python", items=["C1", "c1", "C99"], review="asyncio"),
        DraftTopic(name="Kafka", items=[], review="partições"),
    ],
    questions=[
        DraftQuestion(question="Já usou Kafka?", items=[], tip="Seja honesto sobre Kafka."),
        DraftQuestion(question="Conte um projeto", items=["C2"], tip="Fale do seu Kubernetes."),
    ],
    ask=["Como é o time?", " "],
)
CSV = """Notes:
"When exporting your connection data, some emails may be missing"

First Name,Last Name,URL,Email Address,Company,Position,Connected On
Bia,Lima,https://www.linkedin.com/in/bia,b@pessoal.com,Fintech X S.A.,"Tech Lead, Pix",05 Nov 2025
João,Sá,javascript:alert(1),,Fintech X Brasil,,data ruim
Sem,Empresa,https://www.linkedin.com/in/sem,,,,01 Jan 2024
Ana,Reis,https://www.linkedin.com/in/ana,,Banco Inter,Dev,01 Feb 2024
"""


# --------------------------------------------------------------------- material


def test_evidence_is_always_the_text_of_the_cv():
    prep = build_prep(DRAFT, CV, JOB)
    python, kafka = prep.topics
    assert python.evidence == ["APIs em Python com FastAPI."], "número repetido ou inventado cai"
    assert kafka.evidence == [], "o que não está no CV aparece como lacuna"
    assert prep.questions[0].tip, "Kafka está na vaga"
    assert prep.questions[1].tip == "", "Kubernetes não está no CV nem na vaga"
    assert prep.ask == ["Como é o time?"] and prep.focus == "Backend com filas."
    with pytest.raises(InterviewError):
        build_prep(DRAFT.model_copy(update={"topics": []}), CV, JOB)


def test_prompt_numbers_every_bullet_and_follows_the_job_language():
    items = cv_items(CV)
    assert items["C4"].startswith("Aplicações web") and items["C9"] == "Habilidade: Docker"
    pt, en = (interview_prompt(CV, JOB, None, lang) for lang in ("pt", "en"))
    assert "C4: Aplicações web" in pt and "não invente" in pt
    assert "em inglês (a vaga é em inglês)" in en and "em inglês (" not in pt


# --------------------------------------------------------------------- contatos


def test_reads_the_linkedin_file():
    bia, joao, ana = parse_connections("\ufeff" + CSV)
    assert (bia.name, bia.position) == ("Bia Lima", "Tech Lead, Pix")
    assert bia.connected_on == date(2025, 11, 5)
    assert joao.url is None and joao.position is None and joao.connected_on is None
    assert ana.company == "Banco Inter"
    assert "pessoal.com" not in repr((bia, joao, ana)), "e-mail pessoal nunca entra"


@pytest.mark.parametrize("text", ["", "Nome,Empresa\nBia,X", CSV.split("Bia")[0]])
def test_refuses_the_wrong_file(text):
    with pytest.raises(ValueError):
        parse_connections(text)


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("Itaú", "Itaú Unibanco", True),
        ("Fintech X", "FINTECH X S.A.", True),
        ("Stone", "Stone Brasil Ltda", True),
        ("Inter", "Banco Inter", True),
        ("C6 Bank", "C6", True),
        ("Banco", "Banco Inter", False),
        ("Banco do Brasil", "Banco Inter", False),
        ("Inter", "Internacional", False),
        ("Stone", "Cornerstone", False),
        ("", "Itaú", False),
    ],
)
def test_same_employer(a, b, same):
    assert same_employer(a, b) is same and same_employer(b, a) is same


# -------------------------------------------------------------------------- api


@pytest.fixture
def sessions(paths):
    db.upgrade(paths.db_url)
    engine = db.make_engine(paths.db_url)
    yield db.make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def make(sessions, tmp_path):
    def make(interviewer=None):
        return TestClient(
            create_app(sessions, interviewer=interviewer, frontend_dir=tmp_path / "sem")
        )

    return make


@pytest.fixture
def job_id(sessions):
    with sessions.begin() as s:
        company = Company(name="Fintech X", about="Pagamentos")
        jobs = [
            Job(
                source=Source.GREENHOUSE,
                external_id=ext,
                company=company,
                company_name="Fintech X",
                title="Backend",
                description=text,
                url=f"https://x/{ext}",
                content_hash=ext,
            )
            for ext, text in (("1", "Python e Kafka."), ("2", " "))
        ]
        s.add_all(jobs)
        s.flush()
        return jobs[0].id


def test_material_is_written_on_request_and_kept(make, job_id):
    seen = []

    def interviewer(job, about):
        seen.append((job.title, about))
        return build_prep(DRAFT, CV, job)

    client, url = make(interviewer), f"/api/jobs/{job_id}/interview"
    before = client.get(url).json()
    assert before["prep"] is None and before["can_write"] and seen == []
    assert client.post(url).status_code == 403 and seen == []
    assert client.post(url, headers=WRITE).json()["prep"]["topics"][0]["name"] == "Python"
    after = client.get(url).json()
    assert after["prep"]["ask"] == ["Como é o time?"] and after["created_at"].endswith("+00:00")
    assert client.post(url, headers=WRITE).status_code == 200, "refazer troca o anterior"
    assert seen == [("Backend", "Pagamentos")] * 2
    assert client.get("/api/jobs/999/interview").status_code == 404
    empty = f"/api/jobs/{job_id + 1}/interview"
    assert not client.get(empty).json()["can_write"]
    assert client.post(empty, headers=WRITE).status_code == 409


def test_failure_keeps_the_previous_material(make, job_id):
    url = f"/api/jobs/{job_id}/interview"
    make(lambda job, about: build_prep(DRAFT, CV, job)).post(url, headers=WRITE)

    def out_of_quota(job, about):
        raise LLMUnavailable("limite do plano")

    def broken(job, about):
        raise InterviewError("incompleto")

    for interviewer, status, text in ((out_of_quota, 503, "limite"), (broken, 502, "incompleto")):
        client = make(interviewer)
        r = client.post(url, headers=WRITE)
        assert r.status_code == status and text in r.json()["detail"]
        now = client.get(url).json()
        assert now["prep"] and not now["working"], "dá para tentar de novo"
    assert make().post(url, headers=WRITE).status_code == 404


def test_two_requests_do_not_write_twice(make, job_id):
    started, release = threading.Event(), threading.Event()

    def slow(job, about):
        started.set()
        assert release.wait(10)
        return build_prep(DRAFT, CV, job)

    client, url = make(slow), f"/api/jobs/{job_id}/interview"
    first = threading.Thread(target=client.post, args=[url], kwargs={"headers": WRITE})
    first.start()
    try:
        assert started.wait(10)
        assert client.get(url).json()["working"], "a leitura não espera a IA"
        assert client.post(url, headers=WRITE).status_code == 409
    finally:
        release.set()
        first.join(10)
    assert client.get(url).json()["prep"]


def test_contacts_import_match_and_clear(make, sessions):
    client = make()
    names = lambda company: [  # noqa: E731
        c["name"] for c in client.get("/api/contacts", params={"company": company}).json()["items"]
    ]
    assert client.post("/api/contacts", json={"csv": CSV}).status_code == 403
    for _ in range(2):  # importar de novo não duplica
        assert client.post("/api/contacts", json={"csv": CSV}, headers=WRITE).json()["total"] == 3
    assert names("Fintech X") == ["Bia Lima", "João Sá"]
    assert names("Inter") == ["Ana Reis"] and names("") == [] and names("Nubank") == []
    r = client.post("/api/contacts", json={"csv": "x,y"}, headers=WRITE)
    assert r.status_code == 422 and names("Inter") == ["Ana Reis"], "arquivo errado não apaga"
    client.post("/api/contacts/clear", headers=WRITE)
    with sessions() as s:
        assert s.scalars(select(Contact)).all() == []
