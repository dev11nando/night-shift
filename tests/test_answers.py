"""Banco de respostas: reconhecer a pergunta, escolher a opção certa e nunca chutar."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from night_shift.adapters.questions import Question, greenhouse_questions
from night_shift.adapters.sources.http import PoliteClient, make_client
from night_shift.adapters.storage import db
from night_shift.adapters.storage.answers import AnswersRepository
from night_shift.adapters.storage.models import Company, Job
from night_shift.application.apply import build_candidate, known_answers
from night_shift.config import Profile
from night_shift.domain.answers import BY_KEY, choose_option, clean_value, question_key
from night_shift.domain.enums import Level, Source
from night_shift.domain.form_fields import classify, normalize_label
from night_shift.web.app import create_app
from tests.test_cv import CV

HX = {"HX-Request": "true"}
DECLINE = "Não gostaria de informar"
YES_NO = ["Sim", "Não"]
PROFILE = Profile(
    name="Marcos Fernando Paixao",
    email="m@x.com",
    preferences={"salary": {"pleno": {"clt_min": 6000}, "junior": {"clt_min": 3500}}},
)
BANK = {
    "relative": "nao",
    "referral": "nao",
    "worked_here": "nao",
    "onsite": "sim",
    "salary": "6000",
    "english": "intermediário",
    "seniority": "júnior",
    "meal_card": "não possuo",
}


def cand(company="C6 Bank", **bank):
    c = build_candidate(PROFILE, CV, Path("cv.pdf"), None, saved=BANK | bank, company=company)
    return replace(c, last_company="IORQ")


# ------------------------------------------------- perguntas reais dos formulários


@pytest.mark.parametrize(
    ("label", "options", "expected"),
    [
        ("Possui parentesco com algum funcionário do BTG Pactual?", ["Yes", "No"], "No"),
        ("Você possui grau de parentesco com algum de nossos CSixer?", ["Sim", "Não"], "Não"),
        ("Você é uma pessoa indicada por algum CSixer?", ["Sim", "Não"], "Não"),
        ("Você é indicação de alguma pessoa que trabalha com a gente?", ["Yes", "No"], "No"),
        (
            "Você já trabalhou em algum momento no C6 Bank?",
            ["Sim", "Não", "Sim, já atuei como terceiro"],
            "Não",
        ),
        (
            "Você possui disponibilidade de atuar no modelo 100% presencial em nosso escritório?",
            ["Sim", "Não"],
            "Sim",
        ),
        ("Empresa atual ou última", ["Outra", "Accenture", "Amazon"], "Outra"),
        ("Empresa atual ou última", ["Outra", "IORQ"], "IORQ"),
        (
            "Como você classificaria sua senioridade com base na sua última experiência?",
            ["Jovem aprendiz", "Analista / Engenheiro Junior", "Analista / Engenheiro Pleno"],
            "Analista / Engenheiro Junior",
        ),
        ("Caso possua VR/VA, selecione a bandeira", ["Não possuo", "Alelo", "Caju"], "Não possuo"),
        (
            "Qual seu nível de proficiência em Inglês? *",
            ["Básico", "Intermediário"],
            "Intermediário",
        ),
        (
            "Qual é a sua pretensão salarial?",
            ["Até R$2.000,00", "Entre R$5.000,00 - R$6.000,00", "Entre R$6.000,00 - R$7.000,00"],
            "Entre R$6.000,00 - R$7.000,00",
        ),
        (
            "Qual seu nível de fluência na língua inglesa?",
            ["Básico", "Intermediário"],
            "Intermediário",
        ),
        ("Você possui parentesco com alguém?", None, "Não"),
        ("Do you have a relative at our company?", None, "No"),
        ("Pretensão salarial*", None, "R$ 6.000"),
    ],
)
def test_real_questions(label, options, expected):
    assert cand().resolve(label, options).value == expected


@pytest.mark.parametrize(
    "label",
    [
        "Se sim, informe o e-mail corporativo da pessoa que te indicou!",
        "Caso sim para a pergunta anterior, indique o grau de parentesco",
        "Indique também o nome do parente em questão:",
        "Você já trabalhou com microsserviços em produção?",
        "Quantos anos de experiência você tem com Java?",
        "Quantos anos você tem de experiência com Python?",
        "Qual sua experiência com Kafka?",
    ],
)
def test_left_for_you(label):
    r = cand(years_experience="4").resolve(label)
    assert r.value is None and not r.sensitive


@pytest.mark.parametrize(
    "label",
    [
        "Você está de acordo em fornecer dados confidenciais e manuseados conforme a lei?",
        "Consentimento - Diversidade e Inclusão (D&I)",
        "Data Protection*",
        "Étnico/Racial | Você se autodeclara como uma pessoa:",
        "Quais recursos ou adaptações podem contribuir para sua participação?",
        "Se você marcou sim, insira aqui o número do CID informado em seu laudo médico.",
        "Caso necessite de algum recurso de acessibilidade, por favor especifique",
        "Qual é o seu CPF? (Formato: XXX.XXX.XXX-XX)",
    ],
)
def test_consent_and_health_are_never_answered(label):
    own = {question_key(normalize_label(label)): "sim"}
    r = cand(**own).resolve(label, ["Sim", "Não"])
    assert r.sensitive and r.value is None


# ------------------------------------------------------------------ escolher opção


@pytest.mark.parametrize(
    ("key", "value", "options", "expected"),
    [
        (
            "previous_salary",
            "5000",
            ["até R$ 4.000", "de R$ 4.001 à R$ 6.000"],
            "de R$ 4.001 à R$ 6.000",
        ),
        ("previous_salary", "30000", ["até R$ 2.000", "acima de R$ 20.000"], "acima de R$ 20.000"),
        (
            "previous_salary",
            "nao informar",
            ["Não gostaria de informar", "até R$ 2.000"],
            "Não gostaria de informar",
        ),
        ("previous_salary", "9000", ["até R$ 2.000", "de R$ 2.001 à R$ 4.000"], None),
        ("years_experience", "2", ["Sem experiência", "1 a 3 anos", "4 a 8 anos"], "1 a 3 anos"),
        ("years_experience", "20", ["12 a 15 anos", "Mais de 15 anos"], "Mais de 15 anos"),
        ("degree_status", "completo", ["Completo", "Em Andamento", "Incompleto"], "Completo"),
        ("grad_month", "junho", ["May", "June", "July"], "June"),
        ("country", "Brasil", ["Bahrain +973", "Brazil +55"], "Brazil +55"),
        ("seniority", "júnior", ["Dev Junior", "Analista Junior"], None),
        ("relative", "nao", ["Sim", "Não sei", "Não"], "Não"),
        ("relative", "nao", ["Talvez", "Depende"], None),
        ("english", "fluente", ["Básico", "Intermediário"], None),
    ],
)
def test_choose_option(key, value, options, expected):
    assert choose_option(value, options, BY_KEY[key]) == expected


def test_clean_value():
    assert clean_value(BY_KEY["salary"], "R$ 6.500,00") == "6500"
    assert clean_value(BY_KEY["salary"], "6 mil") == "6000"
    assert clean_value(BY_KEY["relative"], "Não") == "nao"
    assert clean_value(BY_KEY["english"], "avancado") == "avançado"
    assert clean_value(BY_KEY["relative"], "  ") == ""
    for key, bad in (("relative", "talvez"), ("salary", "a combinar"), ("english", "bom")):
        with pytest.raises(ValueError):
            clean_value(BY_KEY[key], bad)


def test_your_answer_for_an_exact_question_wins():
    label = "Qual sua experiência com Kafka?"
    own = {question_key(normalize_label(label)): "Conhecimento conceitual"}
    options = ["Projeto integrações", "Conhecimento conceitual"]
    assert cand(**own).resolve(label + " *", options).value == "Conhecimento conceitual"


# ------------------------------------------------------------------ o que vem do CV


def test_known_answers_come_only_from_cv_and_profile():
    cv = CV.model_copy(
        update={
            "education": [
                type(CV.education[0]).model_validate(
                    {"course": "ADS", "school": "SPTech", "period": "2022-08/2024-06"}
                )
            ]
        }
    )
    known = known_answers(PROFILE, cv, Level.JUNIOR, today=date(2026, 12, 1))
    assert known["salary"] == "3500" and known["degree_status"] == "completo"
    assert (known["grad_year"], known["grad_month"]) == ("2024", "junho")
    assert known_answers(PROFILE, cv, today=date(2023, 1, 1))["degree_status"] == "em andamento"
    assert known_answers(PROFILE, cv)["salary"] == "6000", "sem nível na vaga: pleno"
    assert not {"relative", "referral", "worked_here", "previous_salary"} & known.keys()


def test_saved_answer_beats_the_cv():
    c = build_candidate(PROFILE, CV, Path("x"), None, saved={"salary": "8000"}, level=Level.JUNIOR)
    assert c.resolve("Pretensão salarial").value == "R$ 8.000"


def test_current_company_alone_is_not_the_last_one():
    assert cand().resolve("Empresa atual").value is None
    assert cand().resolve("Empresa atual ou anterior").value == "IORQ"


# ------------------------------------------------------------------ perguntas e painel


def test_greenhouse_questions_include_the_education_section():
    payload = {
        "education": "education_required",
        "questions": [
            {
                "label": "Currículo/CV",
                "required": True,
                "fields": [{"name": "resume", "type": "input_file"}],
            },
            {
                "label": "Possui  parentesco?",
                "required": True,
                "fields": [
                    {
                        "name": "q1",
                        "type": "multi_value_single_select",
                        "values": [{"label": "Sim"}, {"label": "Não"}],
                    }
                ],
            },
        ],
    }
    http = PoliteClient(
        make_client(httpx.MockTransport(lambda r: httpx.Response(200, json=payload))),
        min_interval=0,
    )
    qs = greenhouse_questions(http, "acme", "1")
    assert [q.label for q in qs][:3] == ["Currículo/CV", "Escola", "Escolaridade"]
    assert qs[-1] == Question(
        "Possui parentesco?", True, "multi_value_single_select", ["Sim", "Não"]
    )


QUESTIONS = [
    Question("Nome", True, "input_text"),
    Question("Sobrenome", True, "input_text"),
    Question("CPF", True, "input_text"),
    Question("Possui parentesco com alguém?", True, "multi_value_single_select", ["Sim", "Não"]),
    Question("Qual sua experiência com Kafka?", True, "input_text"),
]


@pytest.fixture
def sessions(paths):
    db.upgrade(paths.db_url)
    engine = db.make_engine(paths.db_url)
    yield db.make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def panel(sessions):
    def make(saved, job):
        return build_candidate(
            PROFILE,
            CV,
            Path("cv_x.pdf"),
            None,
            saved=saved,
            company=job.company_name if job else None,
        )

    return TestClient(
        create_app(sessions, make_candidate=make, form_questions=lambda slug, ext: QUESTIONS)
    )


def test_answers_page_saves_validates_and_clears(panel, sessions):
    html = panel.get("/respostas").text
    assert "Tem parente trabalhando na empresa?" in html and 'placeholder="6000"' in html

    def post(**data):
        return panel.post("/respostas", data=data, headers=HX)

    assert panel.post("/respostas", data={"key": "relative", "value": "nao"}).status_code == 403
    assert "Salva" in post(key="relative", value="nao").headers["HX-Trigger"]
    assert "salvei" in post(key="salary", value="a combinar").headers["HX-Trigger"]
    with sessions() as s:
        assert AnswersRepository(s).bank() == {"relative": "nao"}
    post(key="relative", value="")
    with sessions() as s:
        assert AnswersRepository(s).bank() == {}
    assert post(key="cpf", value="1").status_code == 404
    assert post(key="q:cpf", label="CPF", value="123").status_code == 422, "nunca guarda CPF"


def test_cheat_sheet_shows_and_learns_answers(panel, sessions):
    with sessions.begin() as s:
        company = Company(name="BTG", ats="greenhouse", ats_slug="btg")
        job = Job(
            source=Source.GREENHOUSE,
            external_id="9",
            company=company,
            company_name="BTG",
            title="Dev",
            description="x",
            url="https://x/9",
            content_hash="h",
        )
        s.add(job)
        s.flush()
        job_id = job.id
        AnswersRepository(s).save("relative", "x", "nao")
    html = panel.get(f"/jobs/{job_id}/cola").text
    assert ">Marcos</span>" in html and ">Não</span>" in html
    assert "só você responde" in html and "1 obrigatória sem resposta" in html

    key = question_key(normalize_label("Qual sua experiência com Kafka?"))
    label = "Qual sua experiência com Kafka?"
    panel.post("/respostas", data={"key": key, "label": label, "value": "Conceitual"}, headers=HX)
    html = panel.get(f"/jobs/{job_id}/cola").text
    assert ">Conceitual</span>" in html and "sem resposta" not in html
    assert label in panel.get("/respostas").text
    assert panel.get("/jobs/999/cola").status_code == 404


def test_answer_from_the_cheat_sheet_becomes_general_when_it_can(panel, sessions):
    def post(topic, value):
        data = {"key": "q:x", "label": "Pergunta X", "value": value, "assunto": topic}
        return panel.post("/respostas", data=data, headers=HX)

    post("relative", "No")
    post("english", "Intermediate (B1/B2)")
    post("previous_salary", DECLINE)
    post("salary", "Entre R$5.000,00 - R$6.000,00")
    with sessions() as s:
        assert AnswersRepository(s).bank() == {
            "relative": "nao",
            "english": "intermediário",
            "previous_salary": "nao informar",
            "q:x": "Entre R$5.000,00 - R$6.000,00",
        }, "uma faixa só vale para a pergunta dela"


def test_word_inside_another_is_not_a_city():
    assert classify("Trabalha com velocidade e capacidade?", [], False).field is None


@pytest.mark.parametrize(
    "label",
    [
        "Quantos anos de experiência profissional você possui?",
        "Quantos anos de experiência você tem?",
        "Quantos anos você tem de experiência profissional?",
    ],
)
def test_total_years_of_experience(label):
    assert cand(years_experience="4").resolve(label).value == "4"
