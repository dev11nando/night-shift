"""Monta os dados do candidato para a aplicação assistida a partir do profile e do CV."""

import re
from datetime import date
from pathlib import Path

from night_shift.config import CVMaster, Profile
from night_shift.domain.answers import BY_KEY
from night_shift.domain.candidate import Candidate
from night_shift.domain.enums import Level
from night_shift.domain.text import fold

_UF = {
    "SP": "São Paulo",
    "RJ": "Rio de Janeiro",
    "MG": "Minas Gerais",
    "ES": "Espírito Santo",
    "PR": "Paraná",
    "SC": "Santa Catarina",
    "RS": "Rio Grande do Sul",
    "DF": "Distrito Federal",
    "GO": "Goiás",
    "BA": "Bahia",
    "PE": "Pernambuco",
    "CE": "Ceará",
}


def _url(value: str | None) -> str | None:
    if not value:
        return None
    return value if value.startswith(("http://", "https://")) else f"https://{value}"


def known_answers(
    profile: Profile, cv: CVMaster, level: Level | None = None, today: date | None = None
) -> dict[str, str]:
    """O que já dá para responder com o CV e o profile. Só fatos que estão lá: o que falta
    fica em branco até você preencher na página Respostas."""
    out: dict[str, str] = {}
    targets = profile.preferences.salary
    target = targets.get(level or Level.PLENO) or targets.get(Level.PLENO)
    if target and target.clt_min:
        out["salary"] = str(target.clt_min)

    english = next((la for la in cv.languages if fold(la.name) in ("ingles", "english")), None)
    for choice in BY_KEY["english"].choices:
        if english and fold(choice) == fold(english.level):
            out["english"] = choice

    if cv.education:
        course = cv.education[0]
        out["school"], out["course"] = course.school, course.course
        end = re.search(r"/(\d{4})-(\d{2})$", course.period or "")
        if end:
            year, month = int(end.group(1)), int(end.group(2))
            out["grad_year"] = str(year)
            out["grad_month"] = list(BY_KEY["grad_month"].choices)[month - 1]
            now = today or date.today()
            done = (year, month) <= (now.year, now.month)
            out["degree_status"] = "completo" if done else "em andamento"

    uf = re.search(r",\s*([A-Z]{2})$", cv.contact.location or "")
    if uf and uf.group(1) in _UF:
        out["state"], out["country"] = _UF[uf.group(1)], "Brasil"
    return out


def build_candidate(
    profile: Profile,
    cv: CVMaster,
    resume_pdf: Path,
    cover_letter: str | None,
    *,
    saved: dict[str, str] | None = None,
    company: str | None = None,
    level: Level | None = None,
) -> Candidate:
    """``saved``: suas respostas do banco; ganham do que vem do CV e do profile."""
    first, _, last = profile.name.strip().partition(" ")
    return Candidate(
        first_name=first,
        last_name=last,
        email=profile.email,
        phone=cv.contact.phone,
        location=cv.contact.location,
        linkedin=_url(cv.contact.linkedin),
        github=_url(cv.contact.github),
        current_company=profile.application.current_company,
        resume_pdf=resume_pdf,
        cover_letter=cover_letter,
        answers=profile.application.answers,
        last_company=cv.experiences[0].company if cv.experiences else None,
        bank=known_answers(profile, cv, level) | (saved or {}),
        company=company,
    )
