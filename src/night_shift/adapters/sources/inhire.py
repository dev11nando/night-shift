"""InHire: ATS brasileiro, um board por empresa (``https://<slug>.inhire.app/vagas``).

Só a LISTA de vagas: título, local, modelo e link. O ``robots.txt`` deles libera busca
(links e trechos curtos) e pede que IA use o conteúdo só como referência, então não baixamos
a descrição nem mandamos essas vagas para o LLM (``enums.LINK_ONLY``). Elas aparecem na Fila,
em "Para conferir", sem nota: você abre o link e decide.
"""

import re
from collections.abc import Iterator

from night_shift.adapters.sources.http import PoliteClient
from night_shift.config import CompanyConfig
from night_shift.domain.enums import Source, WorkModel
from night_shift.domain.job import JobPosting
from night_shift.domain.text import fold
from night_shift.ports import SourceError

API_URL = "https://api.inhire.app/job-posts/public/pages"
_WORKPLACE = {
    "remote": WorkModel.REMOTO,
    "hybrid": WorkModel.HIBRIDO,
    "on-site": WorkModel.PRESENCIAL,
}


def job_url(tenant: str, job_id: str, title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", fold(title)).strip("-")
    return f"https://{tenant}.inhire.app/vagas/{job_id}/{slug}"


class InHireSource:
    def __init__(self, http: PoliteClient, company: CompanyConfig) -> None:
        self.http, self.company = http, company
        self.name = f"inhire:{company.slug}"
        self.board = (Source.INHIRE, company.name)

    def fetch(self) -> Iterator[JobPosting]:
        data = self.http.get_json(API_URL, headers={"X-Tenant": self.company.slug})
        rows = data.get("jobsPage") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise SourceError("InHire: a API respondeu num formato inesperado")
        for j in rows:
            if j.get("status") != "published":
                continue
            title = " ".join(j["displayName"].split())
            yield JobPosting(
                source=Source.INHIRE,
                external_id=j["jobId"],
                company_name=self.company.name,
                title=title,
                description="",
                url=job_url(self.company.slug, j["jobId"], title),
                location=j.get("location"),
                work_model=_WORKPLACE.get((j.get("workplaceType") or "").casefold()),
            )
