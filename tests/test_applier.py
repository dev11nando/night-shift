"""Aplicação assistida contra formulários locais que imitam Greenhouse e Lever."""

import pytest
from playwright.sync_api import sync_playwright

from night_shift.adapters.applier.assisted import apply_url, wait_for_confirmation
from night_shift.adapters.applier.form_filler import fill_form
from night_shift.config import FixedAnswer
from night_shift.domain.candidate import Candidate
from night_shift.domain.enums import Source
from night_shift.domain.form_fields import Field, classify, is_confirmation

GREENHOUSE_LIKE = """<!doctype html><html><body><form id="f">
  <label for="first_name">Nome*</label><input id="first_name" required>
  <label for="last_name">Sobrenome*</label><input id="last_name" required>
  <label for="email">E-mail*</label><input id="email" type="text" required>
  <label for="phone">Telefone*</label><input id="phone" type="tel" required>
  <label for="loc">Localização (Cidade)*</label><input id="loc" required>
  <label for="resume">Anexar</label><input id="resume" type="file">
  <label for="q1">CPF:*</label><input id="q1" required>
  <label for="q2">Qual é a sua raça/etnia?*</label><input id="q2" required>
  <label for="q3">LinkedIn:</label><input id="q3">
  <label for="q4">Pretensão salarial*</label><input id="q4" required>
  <label for="cl">Cover Letter</label><textarea id="cl"></textarea>
  <iframe src="data:text/html,recaptcha-enterprise"></iframe>
  <button type="submit">Enviar</button>
</form></body></html>"""

LEVER_LIKE = """<!doctype html><html><body><form>
  <label>Full name ✱<input name="name" required></label>
  <label>Email ✱<input name="email" type="email" required></label>
  <label>Phone ✱<input name="phone" required></label>
  <label>Current company ✱<input name="org" required></label>
  <label>LinkedIn URL ✱<input name="urls[LinkedIn]" required></label>
  <input type="file" name="resume" id="resume-upload-input">
  <fieldset><legend>Disponível para híbrido?</legend>
    <label><input type="radio" name="cards[x][field0]" value="Sim" required>Sim</label>
    <label><input type="radio" name="cards[x][field0]" value="Não" required>Não</label>
  </fieldset>
  <label>Nome da empresa onde estudou<input name="school"></label>
</form></body></html>"""

ANSWERS = [FixedAnswer(pattern=r"pretens|salary", answer="R$ 6.000 CLT")]


@pytest.fixture
def resume(tmp_path):
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 cv")
    return pdf


@pytest.fixture
def cand(resume):
    return Candidate(
        first_name="Marcos",
        last_name="Fernando Paixao",
        email="m@x.com",
        phone="(11) 90000-0000",
        location="São Paulo, SP",
        linkedin="https://linkedin.com/in/m",
        github=None,
        current_company="IORQ",
        resume_pdf=resume,
        cover_letter="Olá, time.\n\nMarcos",
        answers=ANSWERS,
    )


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


# ------------------------------------------------------------------- rótulos


@pytest.mark.parametrize(
    ("label", "has_last", "expected"),
    [
        ("Nome*", True, Field.FIRST_NAME),
        ("Nome", False, Field.FULL_NAME),
        ("Full name ✱", False, Field.FULL_NAME),
        ("Sobrenome*", True, Field.LAST_NAME),
        ("E-mail*", False, Field.EMAIL),
        ("Phone Number", False, Field.PHONE),
        ("LinkedIn URL ✱", False, Field.LINKEDIN),
        ("Current company ✱", False, Field.CURRENT_COMPANY),
        ("Nome da empresa atual", False, Field.CURRENT_COMPANY),
        ("Localização (Cidade)*", False, Field.LOCATION),
        ("Resume/CV ATTACH RESUME/CV", False, Field.RESUME),
        ("Additional information", False, Field.COVER_LETTER),
    ],
)
def test_classify_fields(label, has_last, expected):
    assert classify(label, [], has_last).field is expected


@pytest.mark.parametrize(
    "label",
    [
        "CPF:*",
        "Qual é a sua raça/etnia?*",
        "Qual é a sua identidade de gênero?*",
        "Qual é a sua orientação sexual?*",
        "Você possui alguma deficiência/neurodiversidade?*",
        "Por favor, compartilhe quais pronomes você utiliza.",
        "Data de nascimento",
    ],
)
def test_sensitive_fields_are_never_filled_even_with_answer(label):
    trap = [FixedAnswer(pattern=".*", answer="qualquer coisa")]
    c = classify(label, trap, False)
    assert c.sensitive and c.answer is None and c.field is None


def test_cidade_is_not_mistaken_for_idade():
    assert classify("Cidade", [], False).field is Field.LOCATION


def test_fixed_answer_by_label():
    assert classify("Pretensão salarial*", ANSWERS, False).answer == "R$ 6.000 CLT"
    assert classify("Pergunta qualquer", ANSWERS, False).answer is None


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("Thank you for applying to Acme!", True),
        ("Your application has been submitted.", True),
        ("Obrigado por se candidatar!", True),
        ("Sua candidatura foi enviada com sucesso", True),
        ("Apply for this job", False),
    ],
)
def test_confirmation_text(text, ok):
    assert is_confirmation(text) is ok


def test_apply_urls():
    assert apply_url(Source.GREENHOUSE, "stone", "123") == (
        "https://job-boards.greenhouse.io/stone/jobs/123"
    )
    assert apply_url(Source.LEVER, "neon", "ab").endswith("/neon/ab/apply")
    assert apply_url(Source.ASHBY, "nubank", "x").endswith("/nubank/x/application")
    assert apply_url(Source.GUPY, "x", "1") is None
    assert apply_url(Source.GREENHOUSE, None, "1") is None


# ------------------------------------------------------------- no navegador


def test_fill_greenhouse_like(browser, cand):
    page = browser.new_page()
    page.set_content(GREENHOUSE_LIKE)
    report = fill_form(page, cand)

    assert page.input_value("#first_name") == "Marcos"
    assert page.input_value("#last_name") == "Fernando Paixao"
    assert page.input_value("#email") == "m@x.com"
    assert page.input_value("#q3") == "https://linkedin.com/in/m"
    assert page.input_value("#q4") == "R$ 6.000 CLT"
    assert page.input_value("#cl").startswith("Olá, time.")
    assert page.input_value("#q1") == "", "CPF nunca é preenchido"
    assert page.input_value("#q2") == "", "raça nunca é preenchida"
    assert report.resume_attached
    assert page.eval_on_selector("#resume", "el => el.files[0].name") == "cv.pdf"
    assert set(report.sensitive_skipped) == {"CPF:*", "Qual é a sua raça/etnia?*"}
    assert set(report.unanswered_required) == {"CPF:*", "Qual é a sua raça/etnia?*"}
    assert report.captcha == "recaptcha"
    page.close()


def test_fill_lever_like(browser, cand):
    page = browser.new_page()
    page.set_content(LEVER_LIKE)
    report = fill_form(page, cand)

    assert page.input_value("[name=name]") == "Marcos Fernando Paixao"
    assert page.input_value("[name=org]") == "IORQ"
    assert page.input_value("[name=school]") == "", "não confunde com nome da pessoa"
    assert report.resume_attached, "sem rótulo claro: usa o primeiro upload"
    assert len(report.unanswered_required) == 1, "a pergunta de rádio fica para você"
    assert report.captcha is None
    page.close()


def test_existing_value_is_not_overwritten(browser, cand):
    page = browser.new_page()
    page.set_content('<label for="e">Email</label><input id="e" value="outro@x.com">')
    fill_form(page, cand)
    assert page.input_value("#e") == "outro@x.com"
    page.close()


def test_wait_for_confirmation(browser):
    page = browser.new_page()
    page.set_content(
        "<div id='b'>Formulário</div><script>"
        "setTimeout(() => document.getElementById('b').innerText ="
        " 'Obrigado por se candidatar!', 300)</script>"
    )
    assert wait_for_confirmation(page, 5, poll_s=0.1) == "applied"

    page.set_content("<div>Formulário</div>")
    assert wait_for_confirmation(page, 0.3, poll_s=0.1) == "timeout"

    page.close()
    assert wait_for_confirmation(page, 5, poll_s=0.1) == "skipped"


def test_required_by_asterisk_only_is_reported(browser, cand):
    page = browser.new_page()
    page.set_content(
        '<input id="u" placeholder="Nome da Universidade *">'
        '<input id="g" aria-label="Grau *">'
        '<input id="o" placeholder="Orientação Sexual Afetiva - opcional">'
        '<div style="display:none"><input id="h" placeholder="Escondido *"></div>'
    )
    report = fill_form(page, cand)
    assert report.unanswered_required == ["Nome da Universidade *", "Grau *"]
    page.close()


# Imita o react-select do Greenhouse: input combobox, lista que só existe aberta e um input
# de apoio obrigatório e invisível para leitores de tela.
REACT_SELECT = """<!doctype html><html><body><form>
  <div id="root"></div>
  <label for="nat">Nível de inglês</label>
  <select id="nat"><option value="">Escolha</option><option>Básico</option>
    <option>Intermediário</option></select>
  <fieldset><legend>Você foi indicado por alguém? *</legend>
    <label><input type="checkbox" name="ref[]" required>Sim</label>
    <label><input type="checkbox" name="ref[]" required>Não</label></fieldset>
  <fieldset><legend>Consentimento *</legend>
    <label><input type="radio" name="ok" required>Sim</label>
    <label><input type="radio" name="ok" required>Não</label></fieldset>
</form><script>
const combo = (id, label, options, search) => {
  const box = document.createElement('div');
  box.innerHTML = `<label id="${id}-label" for="${id}">${label}</label>
    <div class="select__control"><input id="${id}" role="combobox" aria-required="true"
      aria-labelledby="${id}-label"></div><input required aria-hidden="true" tabindex="-1">`;
  document.getElementById('root').append(box);
  const input = box.querySelector('[role=combobox]');
  const close = () => { box.querySelector('[role=listbox]')?.remove();
    input.removeAttribute('aria-controls'); };
  const open = () => {
    close();
    input.setAttribute('aria-controls', id + '-listbox');
    const list = document.createElement('div');
    list.id = id + '-listbox'; list.setAttribute('role', 'listbox');
    if (!search || input.value) for (const o of options) {
      const el = document.createElement('div');
      el.setAttribute('role', 'option'); el.textContent = o;
      el.onclick = () => { box.querySelector('.select__single-value')?.remove();
        const v = document.createElement('div'); v.className = 'select__single-value';
        v.textContent = o; input.value = ''; input.before(v); close(); };
      list.append(el);
    }
    box.append(list);
  };
  input.onclick = open; if (search) input.oninput = open;
  input.onkeydown = e => { if (e.key === 'Escape') close(); };
};
combo('rel', 'Possui parentesco com alguém?*', ['Yes', 'No']);
combo('sal', 'Qual a sua pretensão salarial?*', ['Até R$ 4.000', 'De R$ 4.001 a R$ 8.000']);
combo('race', 'Você se identifica com qual raça?*', ['Branca', 'Parda', 'Preta']);
combo('kafka', 'Experiência com Kafka?*', ['Pouca', 'Muita']);
combo('city', 'Localização (cidade)*', ['São Paulo, Brazil', 'São Paulo, Portugal'], true);
</script></body></html>"""


def test_fill_lists_and_option_groups(browser, cand):
    from dataclasses import replace

    bank = {"relative": "nao", "referral": "nao", "salary": "6000", "english": "intermediário"}
    page = browser.new_page()
    page.set_content(REACT_SELECT)
    report = fill_form(page, replace(cand, answers=[], bank=bank))

    def chosen(cid):
        el = page.locator(f"#{cid}").locator("xpath=..").locator(".select__single-value")
        return el.inner_text() if el.count() else None

    assert chosen("rel") == "No" and chosen("sal") == "De R$ 4.001 a R$ 8.000"
    assert chosen("city") == "São Paulo, Brazil"
    assert page.locator("#nat").evaluate("e => e.value") == "Intermediário"
    assert (
        page.get_by_label("Não").first.is_checked()
        and not page.get_by_label("Sim").first.is_checked()
    )
    assert chosen("race") is None, "raça nunca é preenchida"
    assert chosen("kafka") is None, "sem resposta sua, fica para você"
    assert page.locator("[role=listbox]").count() == 0, "não deixa lista aberta"
    assert page.locator("[name=ok]:checked").count() == 0, "consentimento é seu"
    assert set(report.sensitive_skipped) == {
        "Você se identifica com qual raça?*",
        "Consentimento *",
    }
    assert set(report.unanswered_required) == {
        "Você se identifica com qual raça?*",
        "Experiência com Kafka?*",
        "Consentimento *",
    }
    page.close()


def test_email_of_who_referred_you_is_not_your_email(browser, cand):
    page = browser.new_page()
    page.set_content(
        '<label for="e">Se sim, informe o e-mail de quem te indicou</label><input id="e">'
    )
    fill_form(page, cand)
    assert page.input_value("#e") == ""
    page.close()
