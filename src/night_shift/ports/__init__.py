"""Portas (interfaces) que a aplicação usa. Adapters concretos ficam em ``adapters/``.

Ainda por vir (fases seguintes): Applier, CVRenderer, MailDrafts.
"""

from collections.abc import Iterable
from typing import Protocol

from pydantic import BaseModel

from night_shift.domain.enums import Source
from night_shift.domain.job import JobPosting


class SourceError(Exception):
    """Falha de uma fonte; o pipeline registra e segue para a próxima."""


class JobSource(Protocol):
    """``board`` (opcional): ``(fonte, empresa)`` quando ``fetch`` devolve TODAS as vagas
    abertas dessa empresa; aí o pipeline sabe que o que sumiu da lista fechou."""

    name: str

    def fetch(self) -> Iterable[JobPosting]: ...


class OpenChecker(Protocol):
    """Confere pelo link se uma vaga ainda aceita candidatura. ``SourceError`` = não deu para
    saber (site fora do ar); a vaga fica como está."""

    source: Source

    def is_open(self, url: str) -> bool: ...


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class LLMProvider(Protocol):
    model: str

    def complete_json[T: BaseModel](self, system: str, prompt: str, schema: type[T]) -> T: ...


class LLMUnavailable(Exception):
    """Modelo/servidor fora do ar: o pipeline para a etapa de LLM, sem falhar o resto."""
