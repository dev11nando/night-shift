import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from night_shift.adapters.storage import db
from night_shift.config import load_cv
from night_shift.web import cv_api
from night_shift.web.app import create_app

WRITE = {"X-Night-Shift": "1"}
CV = """\
# Meu CV: só fatos.
headline: Backend
contact:
  phone: (11) 90000-0000   # celular

summary: >
  Um resumo que ocupa
  duas linhas.

# Do mais novo para o mais velho
experiences:
  - company: Acme Ltda
    role: Dev
    period: 2024-02/2026-08
    bullets:
      - id: acme-apis
        text: APIs em Python.
        tags: [python]   # usado na nota
      - id: acme-aws
        text: Serverless na AWS.
        tags: [aws]

courses:
  - "Full Cycle: Docker"

skills: [Python, AWS]
"""


@pytest.fixture
def cfg(paths):
    paths.profile_file.write_text("name: Ana Lima\nemail: ana@example.com\n", encoding="utf-8")
    paths.cv_file.write_text(CV, encoding="utf-8")
    return paths


@pytest.fixture
def client(cfg):
    db.upgrade(cfg.db_url)
    engine = db.make_engine(cfg.db_url)
    yield TestClient(
        create_app(
            db.make_session_factory(engine),
            cv_dir=cfg.cv_output_dir,
            profile_file=cfg.profile_file,
            cv_source=cfg.cv_profile_file,
            frontend_dir=cfg.root / "sem-front",
        )
    )
    engine.dispose()


def get(client, lang="pt"):
    return client.get(f"/api/cv/python/{lang}").json()


def save(client, doc, lang="pt", **headers):
    body = {"cv": doc["cv"], "version": doc["version"]}
    return client.post(f"/api/cv/python/{lang}", json=body, headers=headers or WRITE)


def pdfs(cfg) -> list[Path]:
    return sorted(cfg.cv_output_dir.glob("*")) if cfg.cv_output_dir.exists() else []


def test_edit_keeps_comments_and_makes_the_pdf(client, cfg):
    doc = get(client)
    exp = doc["cv"]["experiences"][0]
    exp["bullets"] = [
        exp["bullets"][1],
        exp["bullets"][0] | {"text": "APIs  em Python\ncom FastAPI. "},
        {"id": "new:1", "text": "Atenção: " + "texto longo " * 15, "tags": []},
        {"id": "new:2", "text": "  ", "tags": []},
    ]
    doc["cv"]["skills"] += ["2024", "Sim: não", "no"]
    r = save(client, doc)
    assert r.status_code == 200, r.text

    text = cfg.cv_file.read_text(encoding="utf-8")
    for kept in (
        "# Meu CV",
        "# celular",
        "# Do mais novo",
        "# usado na nota",
        "Um resumo que ocupa\n",
    ):
        assert kept in text
    cv = load_cv(cfg.cv_file)
    bullets = cv.experiences[0].bullets
    assert [b.id for b in bullets] == ["acme-aws", "acme-apis", "acme-ltda-1"]
    assert bullets[1].text == "APIs em Python com FastAPI." and bullets[1].tags == ["python"]
    assert cv.skills == ["Python", "AWS", "2024", "Sim: não", "no"]
    assert cfg.cv_file.with_name("cv_master.bak.yaml").read_text(encoding="utf-8") == CV
    (pdf,) = pdfs(cfg)
    assert pdf.read_bytes().startswith(b"%PDF")

    # De novo: o nome do PDF se mantém e o conteúdo muda.
    before, doc = pdf.read_bytes(), r.json()
    doc["cv"]["headline"] = "Backend Python"
    assert save(client, doc).status_code == 200
    assert pdfs(cfg) == [pdf] and pdf.read_bytes() != before


def test_saving_the_same_does_not_touch_the_file(client, cfg):
    assert save(client, get(client)).status_code == 200
    assert cfg.cv_file.read_text(encoding="utf-8") == CV


def test_renaming_and_removing(client, cfg):
    doc = get(client)
    doc["cv"]["experiences"][0]["company"] = "Acme S.A."
    doc["cv"]["experiences"].append(
        {"company": "Beta", "role": "Dev", "period": "2023", "bullets": []}
    )
    doc["cv"]["courses"] = []
    doc["cv"]["contact"] |= {"phone": None, "github": "github.com/ana"}
    assert save(client, doc).status_code == 200
    cv = load_cv(cfg.cv_file)
    assert [e.company for e in cv.experiences] == ["Acme S.A.", "Beta"]
    assert cv.experiences[1].period == "2023" and cv.courses == []
    assert cv.contact.phone is None and cv.contact.github == "github.com/ana"


def test_preview_writes_nothing(client, cfg):
    cv = get(client)["cv"] | {"headline": "Outro"}
    r = client.post("/api/cv/python/pt/preview", json=cv, headers=WRITE)
    assert base64.b64decode(r.json()["image"]).startswith(b"\x89PNG")
    assert r.json()["pages"] == 1 and r.json()["trimmed_bullets"] == 0
    assert pdfs(cfg) == [] and cfg.cv_file.read_text(encoding="utf-8") == CV


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"experiences": []}, "ao menos uma experiência"),
        (
            {"experiences": [{"company": " ", "role": "", "period": "2024", "bullets": []}]},
            "Experiência 1: falta empresa e cargo",
        ),
        ({"languages": [{"name": "Inglês", "level": ""}]}, "Idioma 1: falta nível"),
    ],
)
def test_incomplete_cv_is_refused(client, cfg, change, message):
    doc = get(client)
    doc["cv"] |= change
    r = save(client, doc)
    assert r.status_code == 422 and message in r.json()["detail"]
    assert cfg.cv_file.read_text(encoding="utf-8") == CV


def test_file_changed_outside_is_not_overwritten(client, cfg):
    doc = get(client)
    cfg.cv_file.write_text(CV + "# mexi à mão\n", encoding="utf-8")
    doc["cv"]["headline"] = "X"
    assert save(client, doc).status_code == 409
    assert cfg.cv_file.read_text(encoding="utf-8").endswith("# mexi à mão\n")


def test_text_and_pdf_change_together(client, cfg, monkeypatch):
    doc = save(client, get(client)).json()
    (pdf,) = pdfs(cfg)
    before = pdf.read_bytes()
    doc["cv"]["headline"] = "X"

    def locked(*_):
        raise PermissionError

    with monkeypatch.context() as m:
        m.setattr(cv_api.os, "replace", locked)
        r = save(client, doc)
    assert r.status_code == 409 and "aberto em outro programa" in r.json()["detail"]
    with monkeypatch.context() as m:
        m.setattr(cv_api, "save_cv", locked)
        assert save(client, doc).status_code == 500
    assert cfg.cv_file.read_text(encoding="utf-8") == CV
    assert pdfs(cfg) == [pdf] and pdf.read_bytes() == before


def test_gaps_between_languages(client, cfg):
    assert get(client)["has_other"] is False
    assert client.get("/api/cv/python/en").status_code == 404
    cfg.cv_en_file.write_text(CV, encoding="utf-8")
    doc = get(client)
    assert doc["has_other"] is True and doc["gaps"] == []
    doc["cv"]["experiences"][0]["bullets"].pop()
    expected = ["Itens em Acme Ltda: 1 em português, 2 em inglês"]
    assert save(client, doc).json()["gaps"] == expected
    assert get(client, "en")["gaps"] == expected


def test_only_the_app_can_save(client, cfg):
    assert save(client, get(client), Accept="*/*").status_code == 403
    assert client.get("/api/cv/cobol/pt").status_code == 422


def test_profile_lists_cvs_without_pdf_and_pdf_is_never_stale(client, cfg):
    row = {"stack": "python", "lang": "pt", "name": None, "editable": True}
    assert client.get("/api/profile").json()["cvs"] == [row]
    save(client, get(client))
    (pdf,) = pdfs(cfg)
    r = client.get(f"/api/profile/cv/{pdf.name}")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
