"""Seus contatos do LinkedIn, lidos do arquivo que você mesmo exporta (Connections.csv).

O e-mail que vem no arquivo é ignorado de propósito: é pessoal e o sistema não usa."""

import csv
import re
from dataclasses import dataclass
from datetime import date, datetime

from night_shift.domain.text import fold

# Palavras que sozinhas não identificam uma empresa.
_GENERIC = {"banco", "bank", "grupo", "group", "tech", "tecnologia", "consultoria", "empresa"}
_SUFFIXES = {"sa", "ltda", "inc", "llc", "ltd", "me", "eireli", "brasil", "brazil", "corp"}
_ARTICLES = {"do", "da", "de", "dos", "das"}


@dataclass(frozen=True)
class Connection:
    name: str
    company: str
    position: str | None
    url: str | None
    connected_on: date | None


def _day(text: str) -> date | None:
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    m = re.fullmatch(r"(\d{1,2}) (\w{3})\w* (\d{4})", text.strip())
    if not m or m[2].lower() not in months:
        return None
    try:
        return datetime(int(m[3]), months.index(m[2].lower()) + 1, int(m[1])).date()
    except ValueError:
        return None


def parse_connections(text: str) -> list[Connection]:
    """Contatos com empresa informada. ``ValueError`` se não for o arquivo certo."""
    lines = text.lstrip("\ufeff").splitlines()
    # O LinkedIn põe um aviso antes do cabeçalho.
    start = next((i for i, ln in enumerate(lines) if ln.startswith("First Name,")), None)
    if start is None:
        raise ValueError("este não parece ser o Connections.csv do LinkedIn")
    out = []
    for row in csv.DictReader(lines[start:]):
        name = f"{row.get('First Name') or ''} {row.get('Last Name') or ''}".strip()
        company = (row.get("Company") or "").strip()
        if not name or not company:
            continue
        url = (row.get("URL") or "").strip()
        out.append(
            Connection(
                name=name[:200],
                company=company[:200],
                position=(row.get("Position") or "").strip()[:200] or None,
                url=url[:500] if url.startswith("https://www.linkedin.com/") else None,
                connected_on=_day(row.get("Connected On") or ""),
            )
        )
    if not out:
        raise ValueError("o arquivo não tem nenhum contato com empresa")
    return out


def _words(company: str) -> list[str]:
    words = re.findall(r"\w+", re.sub(r"\bs[./]?a\b\.?", " ", fold(company)))
    while len(words) > 1 and words[-1] in _SUFFIXES:
        words.pop()
    if len(words) > 1 and words[0] in _GENERIC and words[1] not in _ARTICLES:
        words = words[1:]
    return words


def same_employer(a: str, b: str) -> bool:
    """Mesmo nome, ou um é o começo do outro ("Itaú" e "Itaú Unibanco"). Pode errar com nomes
    parecidos, por isso a tela sempre mostra a empresa como está no contato."""
    short, long = sorted((_words(a), _words(b)), key=len)
    if not short or set(short) <= _GENERIC:
        return False
    return long[: len(short)] == short
