"""Extensão de verdade num Chromium de verdade, contra um formulário local."""

import base64
import hashlib
import json
import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from night_shift.adapters.storage import db
from night_shift.adapters.storage.answers import AnswersRepository
from night_shift.adapters.storage.models import Job, Score
from night_shift.adapters.storage.review import ReviewRepository
from night_shift.domain.candidate import Candidate
from night_shift.domain.enums import ApplicationStatus, Source
from night_shift.domain.job_urls import job_ids
from night_shift.web.app import create_app
from night_shift.web.extension_api import EXTENSION_ID, ORIGIN, PageField, resolve_fields

EXTENSION = Path(__file__).parents[1] / "extension"
FORM_URL = "https://job-boards.greenhouse.io/fintech/jobs/9001"
FORM = """<!doctype html><meta charset="utf-8"><form onsubmit="window.enviou = true; return false">
  <label for="fn">Nome*</label><input id="fn" required>
  <label for="ln">Sobrenome*</label><input id="ln" required>
  <label for="em">E-mail*</label><input id="em" value="ja@preenchi.com">
  <label for="cpf">CPF*</label><input id="cpf" required>
  <label for="kafka">Experiência com Kafka?*</label><input id="kafka" required>
  <label for="pq">Por que nós?*</label><textarea id="pq"></textarea>
  <label for="cv">Anexar currículo</label><input type="file" id="cv" name="resume">
  <label for="cl">Anexar carta</label><input type="file" id="cl" name="cover_letter">
  <fieldset><legend>Possui parentesco com alguém da empresa?*</legend>
    <label><input type="radio" name="p" value="1">Sim</label>
    <label><input type="radio" name="p" value="0">Não</label></fieldset>
  <label><input type="checkbox" id="ok" required>Li e concordo com os termos*</label>
  <div class="select__control" id="ctl"><div class="select__single-value"></div>
    <input role="combobox" id="ing" aria-labelledby="ingl" aria-expanded="false"></div>
  <span id="ingl">Qual seu nível de inglês?*</span>
  <button id="enviar">Enviar</button>
</form>
<script>
  const ing = document.getElementById("ing"), ctl = document.getElementById("ctl");
  const close = () => { document.getElementById("lb")?.remove();
    ing.setAttribute("aria-expanded", "false"); ing.removeAttribute("aria-controls"); };
  ctl.addEventListener("click", () => {
    if (document.getElementById("lb")) return close();
    const lb = document.createElement("div"); lb.id = "lb"; lb.setAttribute("role", "listbox");
    for (const t of ["Básico", "Intermediário", "Avançado"]) {
      const o = document.createElement("div"); o.setAttribute("role", "option"); o.textContent = t;
      o.onclick = () => { ctl.firstChild.textContent = t; close(); };
      lb.append(o);
    }
    document.body.append(lb);
    ing.setAttribute("aria-expanded", "true"); ing.setAttribute("aria-controls", "lb");
  });
  ing.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
</script>"""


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
    (folder / "cv_ana.pdf").write_bytes(b"%PDF-1.4 ana")
    return folder


@pytest.fixture
def app(sessions, cv_dir):
    def make(bank, job):
        return Candidate(
            "Ana",
            "Lima",
            "ana@x.com",
            None,
            None,
            None,
            None,
            None,
            cv_dir / "cv_ana.pdf",
            None,
            bank=bank,
            company=job.company_name if job else None,
        )

    return create_app(sessions, make_candidate=make, cv_dir=cv_dir)


@pytest.fixture
def job_id(sessions):
    with sessions.begin() as s:
        job = Job(
            source=Source.GREENHOUSE,
            external_id="9001",
            company_name="Fintech X",
            title="Backend Python",
            description="x",
            url=FORM_URL,
            content_hash="h",
        )
        s.add(job)
        s.flush()
        s.add(Score(job_id=job.id, llm_score=80, red_flags=[]))
        bank = AnswersRepository(s)
        bank.save("relative", "x", "nao")
        bank.save("english", "x", "intermediario")
        return job.id


# ------------------------------------------------------------------ endereços


def gupy(job_id):
    return base64.b64encode(
        json.dumps({"jobId": job_id, "source": "gupy_portal"}).encode()
    ).decode()


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://carreiras.btgpactual.com/vagas?gh_jid=6249954004", ["6249954004"]),
        ("https://job-boards.eu.greenhouse.io/getnet/jobs/4955618101", ["4955618101"]),
        ("https://boards.greenhouse.io/embed/job_app?for=x&token=123456", ["123456"]),
        (f"https://uol.gupy.io/job/{gupy(12976986)}?jobBoardSource=gupy_portal", ["12976986"]),
        ("https://uol.gupy.io/jobs/12976986", ["12976986"]),
        (
            "https://cora.inhire.app/vagas/D7D00E48-39fd-49ae-9921-ea31e494bd9c/dev",
            ["d7d00e48-39fd-49ae-9921-ea31e494bd9c"],
        ),
        ("https://x.gupy.io/job/nao-e-base64-valido", []),
        ("https://example.com/", []),
    ],
)
def test_job_ids_from_urls(url, expected):
    assert job_ids(url) == expected


# ------------------------------------------------------------------------ API


def test_manifest_key_gives_the_id_the_panel_trusts():
    key = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))["key"]
    digest = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
    assert "".join(chr(ord("a") + int(c, 16)) for c in digest) == EXTENSION_ID


@pytest.mark.parametrize("origin", [None, "https://evil.example", "chrome-extension://" + "a" * 32])
def test_only_our_extension_is_served(app, job_id, origin):
    client = TestClient(app, headers={"Origin": origin} if origin else {})
    for path in ("job", "resolve", "cv", "learn", "sent"):
        r = client.post(f"/api/extension/{path}", json={"job_id": job_id, "fields": []})
        assert r.status_code == 403, path


def test_job_lookup_uses_the_tab_memory_and_never_guesses(app, sessions, job_id):
    client = TestClient(app, headers={"Origin": ORIGIN})

    def find(**body):
        return client.post("/api/extension/job", json=body).json()

    assert find(url=FORM_URL)["job"]["id"] == job_id
    assert find(url="https://x.gupy.io/candidates/form")["job"] is None
    assert find(url="https://x.gupy.io/candidates/form", job_id=job_id)["job"]["id"] == job_id
    assert find(url=FORM_URL, text="Thank you for applying!")["looks_sent"]
    with sessions.begin() as s:
        s.add(
            Job(
                source=Source.GUPY,
                external_id="9001",
                company_name="Outra",
                title="Outra",
                description="x",
                url="https://o",
                content_hash="o",
            )
        )
    assert find(url=FORM_URL)["job"] is None, "mesmo número em duas fontes: não chuta"


def test_sent_does_not_undo_an_interview(app, sessions, job_id):
    client = TestClient(app, headers={"Origin": ORIGIN})
    client.post("/api/extension/sent", json={"job_id": job_id})
    with sessions.begin() as s:
        assert s.get(Job, job_id).application.status is ApplicationStatus.APPLIED_MANUAL
        ReviewRepository(s).decide(job_id, ApplicationStatus.INTERVIEW)
    client.post("/api/extension/sent", json={"job_id": job_id})
    with sessions() as s:
        assert s.get(Job, job_id).application.status is ApplicationStatus.INTERVIEW


def test_learn_refuses_personal_questions(app, sessions, job_id):
    client = TestClient(app, headers={"Origin": ORIGIN})
    answers = [
        {"label": "CPF", "value": "123"},
        {"label": "Qual seu gênero?", "value": "x"},
        {"label": "Aceito os termos", "value": "sim"},
        {"label": "E-mail", "value": "a@b.c"},
        {"label": "Conhece Kafka?", "value": "Sim"},
    ]
    r = client.post("/api/extension/learn", json={"job_id": job_id, "answers": answers})
    assert r.json()["message"] == "1 resposta guardada."
    with sessions() as s:
        assert set(AnswersRepository(s).bank()) == {"relative", "english", "q:conhece kafka"}


def field(ref, label, hint=""):
    return PageField(ref=ref, kind="file", label=label, hint=hint)


def test_resume_goes_only_to_the_resume_upload(tmp_path):
    cand = Candidate("A", "B", "e", None, None, None, None, None, tmp_path / "x.pdf", None)

    def resume(*fields):
        return [a.ref for a in resolve_fields(cand, list(fields)) if a.resume]

    letter, plain = field("1", "Cover Letter"), field("2", "Anexar", "Anexar resume")
    assert resume(letter, plain) == ["2"]
    assert resume(letter) == [], "carta não é currículo"
    assert resume(field("1", "Escolher arquivo")) == ["1"]
    assert resume(field("1", "Laudo médico")) == []
    assert resume(field("1", "Arquivo"), field("2", "Outro arquivo")) == []


# ------------------------------------------------------------------ navegador


@pytest.fixture
def panel(app):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield port
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def chrome(panel, tmp_path):
    """Chromium com a extensão apontada para o painel de teste."""
    copy = tmp_path / "extension"
    shutil.copytree(EXTENSION, copy)
    for name in ("manifest.json", "background.js"):
        file = copy / name
        text = file.read_text(encoding="utf-8")
        file.write_text(text.replace("127.0.0.1:8765", f"127.0.0.1:{panel}"), encoding="utf-8")
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            tmp_path / "profile",
            channel="chromium",
            headless=True,
            args=[f"--disable-extensions-except={copy}", f"--load-extension={copy}"],
        )
        context.route(
            FORM_URL, lambda r: r.fulfill(body=FORM, content_type="text/html; charset=utf-8")
        )
        yield context
        context.close()


def open_popup(context, page):
    if not context.service_workers:
        context.wait_for_event("serviceworker")
    worker = context.service_workers[0]
    tab = worker.evaluate("async u => (await chrome.tabs.query({ url: u }))[0].id", page.url)
    popup = context.new_page()
    popup.goto(f"chrome-extension://{EXTENSION_ID}/popup.html?tab={tab}")
    popup.wait_for_selector("body[data-ready]")
    return popup


def test_extension_fills_learns_and_marks_as_sent(chrome, sessions, job_id):
    page = chrome.new_page()
    page.goto(FORM_URL)
    popup = open_popup(chrome, page)
    assert popup.inner_text("h1") == "Backend Python"
    popup.click("#fill")
    popup.wait_for_selector("text=campos preenchidos")
    report = popup.inner_text("#report")

    def value(sel):
        return page.input_value(sel)

    assert value("#fn") == "Ana" and value("#ln") == "Lima"
    assert value("#em") == "ja@preenchi.com", "não troca o que você escreveu"
    assert page.is_checked("input[name=p][value='0']")
    assert page.inner_text(".select__single-value") == "Intermediário"
    assert page.evaluate("document.querySelector('#cv').files[0].name") == "cv_ana.pdf"
    assert page.evaluate("document.querySelector('#cl').files.length") == 0
    # Pessoal e aceite ficam intocados, e nada foi enviado.
    assert value("#cpf") == "" and not page.is_checked("#ok")
    assert page.evaluate("window.enviou") is None
    missing, personal = report.split("Só você responde")
    assert "Kafka" in missing and "CPF" not in missing
    assert "CPF" in personal and "concordo" in personal

    # Você responde o resto; a extensão oferece guardar, menos o texto longo.
    page.fill("#kafka", "Conceitual")
    page.fill("#pq", "Porque a Fintech X " + "é ótima " * 20)
    page.fill("#cpf", "000")
    popup.reload()
    popup.wait_for_selector("body[data-ready]")
    offered = popup.inner_text("#learn")
    assert "Kafka" in offered and "CPF" not in offered
    assert popup.locator("#learn input:checked").count() == 1
    popup.click("#learn button")
    popup.wait_for_selector("text=1 resposta guardada")

    popup.click("#sent")
    popup.wait_for_selector("text=Marcada como enviada")
    with sessions() as s:
        assert s.get(Job, job_id).application.status is ApplicationStatus.APPLIED_MANUAL
        assert AnswersRepository(s).bank()["q:experiencia com kafka"] == "Conceitual"


def test_popup_explains_when_the_panel_is_closed(chrome, panel, job_id):
    page = chrome.new_page()
    page.goto(FORM_URL)
    chrome.route("**/api/extension/**", lambda r: r.abort())
    popup = open_popup(chrome, page)
    assert "está fechado" in popup.inner_text("#error")
