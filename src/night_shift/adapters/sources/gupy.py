"""Gupy: busca por termo na API que o próprio portal usa (``/api/job-search/jobs``).

Pública e sem login; o ``robots.txt`` do portal libera tudo. Não é documentada e já mudou de
endereço uma vez (out/2026), então, se ela falhar, lemos a página de busca (Next.js), que
embute as mesmas vagas em ``__NEXT_DATA__``, de 12 em 12.
"""

import json
import re
from collections.abc import Iterator
from datetime import datetime
from urllib.parse import quote, urlparse

from night_shift.adapters.sources.html_text import html_to_text
from night_shift.adapters.sources.http import PoliteClient
from night_shift.domain.enums import Contract, Source, WorkModel
from night_shift.domain.job import JobPosting
from night_shift.domain.text import fold
from night_shift.ports import SourceError

API_URL = "https://portal.gupy.io/api/job-search/jobs"
SEARCH_URL = "https://portal.gupy.io/job-search/term={term}&page={page}"
PAGE_SIZE = 100  # máximo que a API aceita
MAX_PAGES = 5  # por termo; a ordem é da mais nova para a mais antiga

_NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_WORKPLACE = {
    "remote": WorkModel.REMOTO,
    "hybrid": WorkModel.HIBRIDO,
    "on-site": WorkModel.PRESENCIAL,
}
_CONTRACT = {"vacancy_type_effective": Contract.CLT, "vacancy_legal_entity": Contract.PJ}
# Banco de talentos não é vaga aberta.
_SKIP_TYPES = {"vacancy_type_talent_pool"}
_CODE_PREFIX = re.compile(r"^\d{4,}\s*[-\u2013|]\s*")
_NOT_TEXT = re.compile(r"[^\w\s&.,|/()#'-]")


def parse_search_page(html: str) -> list[dict]:
    m = _NEXT_DATA.search(html)
    if not m:
        raise SourceError("Gupy: __NEXT_DATA__ não encontrado (layout do portal mudou?)")
    try:
        data = json.loads(m.group(1))
        return data["props"]["pageProps"]["initialJobList"]["data"]
    except (ValueError, KeyError, TypeError) as e:
        raise SourceError(f"Gupy: formato inesperado em __NEXT_DATA__: {e}") from e


def company_name(j: dict) -> str:
    """Nome da página de carreiras, quando ele bate com o subdomínio da empresa.

    ``careerPageName`` é texto livre: há "Itaú Unibanco" (``vemproitau``), mas também
    "ADMINISTRADOR DE REDES" (``vagasstefanini``). Sem palavra em comum, fica o subdomínio,
    que é estável.
    """
    host = urlparse(j["jobUrl"]).hostname or ""
    sub = host.removesuffix(".gupy.io").split("&")[0] or "gupy"
    name = " ".join(_NOT_TEXT.sub("", j.get("careerPageName") or "").split())
    flat = re.sub(r"\W", "", sub)
    words = [w for w in re.findall(r"\w+", fold(name)) if len(w) >= 3 and w != "vagas"]
    return name if any(w in flat for w in words) else sub


# Estados com o nome da capital: "Campinas, São Paulo" não pode passar por São Paulo capital.
_UF = {"sao paulo": "SP", "rio de janeiro": "RJ"}


def _inactive(url: str) -> bool:
    """Empresa que saiu da Gupy: a busca ainda lista a vaga, em ``x&123&inactive.gupy.io``, um
    endereço que nem existe."""
    return "&inactive." in (urlparse(url).hostname or "")


def _location(j: dict) -> str | None:
    city, state = j.get("city") or "", j.get("state") or ""
    if not city:
        return state or None
    if fold(city) == "sp":
        city = "São Paulo"
    return ", ".join(p for p in (city, _UF.get(fold(state), state)) if p)


class GupySource:
    name = "gupy"

    def __init__(self, http: PoliteClient, terms: list[str]) -> None:
        self.http, self.terms = http, terms

    def _api(self, term: str) -> Iterator[dict]:
        for page in range(MAX_PAGES):
            data = self.http.get_json(
                API_URL, jobName=term, limit=PAGE_SIZE, offset=page * PAGE_SIZE
            )
            rows = data.get("data") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise SourceError("Gupy: a API respondeu num formato inesperado")
            yield from rows
            # ``pagination.total`` não é confiável; página incompleta é o fim da lista.
            if len(rows) < PAGE_SIZE:
                return

    def _pages(self, term: str) -> Iterator[dict]:
        for page in range(1, MAX_PAGES + 1):
            url = SEARCH_URL.format(term=quote(term), page=page)
            rows = parse_search_page(self.http.get(url).text)
            yield from rows
            if len(rows) < 12:
                return

    def _search(self, term: str) -> list[dict]:
        try:
            return list(self._api(term))
        except SourceError:
            return list(self._pages(term))

    def fetch(self) -> Iterator[JobPosting]:
        seen: set[str] = set()
        for term in self.terms:
            for j in self._search(term):
                job_id = str(j["id"])
                host = urlparse(j["jobUrl"]).hostname or ""
                if _inactive(j["jobUrl"]):
                    continue
                # O portal também lista vagas de outros sites; essas não são da Gupy.
                if job_id in seen or not host.endswith("gupy.io") or j.get("type") in _SKIP_TYPES:
                    continue
                seen.add(job_id)
                published = j.get("publishedDate")
                yield JobPosting(
                    source=Source.GUPY,
                    external_id=job_id,
                    company_name=company_name(j),
                    title=_CODE_PREFIX.sub("", j["name"].strip()),
                    description=html_to_text(j.get("description")),
                    url=j["jobUrl"],
                    location=_location(j),
                    work_model=_WORKPLACE.get(j.get("workplaceType") or ""),
                    contract=_CONTRACT.get(j.get("type") or ""),
                    published_at=(
                        datetime.fromisoformat(published.replace("Z", "+00:00"))
                        if published
                        else None
                    ),
                )


class GupyChecker:
    """A busca da Gupy não serve para saber o que fechou: não lista tudo e ainda mostra vaga
    encerrada. A página da vaga traz o status oficial."""

    source = Source.GUPY

    def __init__(self, http: PoliteClient) -> None:
        self.http = http

    def is_open(self, url: str) -> bool:
        if _inactive(url):
            return False
        try:
            html = self.http.get(url).text
        except SourceError as e:
            response = getattr(e.__cause__, "response", None)
            if response is not None and response.status_code in (404, 410):
                return False
            raise
        m = _NEXT_DATA.search(html)
        try:
            status = json.loads(m.group(1))["props"]["pageProps"]["job"]["status"]
        except (AttributeError, ValueError, KeyError, TypeError) as e:
            raise SourceError("Gupy: a página da vaga mudou de formato") from e
        return status == "published"  # closed, canceled e frozen não aceitam candidatura
