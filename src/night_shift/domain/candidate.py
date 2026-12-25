"""O que o sistema sabe responder sozinho num formulário, campo a campo.

Usado por quem preenche (Playwright) e pela cola do painel, para os dois darem sempre a mesma
resposta. Puro: não conhece navegador nem banco.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from night_shift.config import FixedAnswer
from night_shift.domain.answers import as_text, choose_option
from night_shift.domain.form_fields import Field, classify, normalize_label
from night_shift.domain.text import fold

_OTHER = re.compile(r"^(outr[ao]s?|others?)\b")


@dataclass(frozen=True)
class Resolved:
    """``value`` é o texto a escrever ou a opção a escolher; None = fica para você."""

    value: str | None = None
    sensitive: bool = False
    topic: str | None = None


@dataclass(frozen=True)
class Candidate:
    first_name: str
    last_name: str
    email: str
    phone: str | None
    location: str | None
    linkedin: str | None
    github: str | None
    current_company: str | None
    resume_pdf: Path
    cover_letter: str | None
    answers: list[FixedAnswer] = field(default_factory=list)
    last_company: str | None = None
    # Banco de respostas: {assunto ou "q:pergunta": valor}
    bank: dict[str, str] = field(default_factory=dict)
    company: str | None = None  # empresa da vaga

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def value_for(self, f: Field) -> str | None:
        return {
            Field.FIRST_NAME: self.first_name,
            Field.LAST_NAME: self.last_name,
            Field.FULL_NAME: self.full_name,
            Field.EMAIL: self.email,
            Field.PHONE: self.phone,
            Field.LOCATION: self.location,
            Field.LINKEDIN: self.linkedin,
            Field.GITHUB: self.github,
            Field.CURRENT_COMPANY: self.current_company,
            Field.COVER_LETTER: self.cover_letter,
        }.get(f)

    def _company_for(self, label: str) -> str | None:
        """ "Empresa atual ou última" aceita a última; "empresa atual" sozinha, só a atual."""
        if self.current_company:
            return self.current_company
        past = re.search(r"\b(ultima|anterior|last|previous|most recent)\b", normalize_label(label))
        return self.last_company if past else None

    def resolve(
        self, label: str, options: list[str] | None = None, *, has_last_name: bool = False
    ) -> Resolved:
        """Resposta para o campo. ``options``: textos da lista, se for de escolher."""
        c = classify(label, self.answers, has_last_name, self.company, self.bank)
        if c.sensitive:
            return Resolved(sensitive=True)
        key = c.topic.key if c.topic else None

        if c.field is Field.CURRENT_COMPANY:
            value = self._company_for(label)
            if value and options is not None:
                other = [o for o in options if _OTHER.search(fold(o).strip())]
                picked = choose_option(value, options) or (other[0] if len(other) == 1 else None)
                return Resolved(picked)
            return Resolved(value)

        value = c.answer if c.answer is not None else (self.value_for(c.field) if c.field else None)
        if not value:
            return Resolved(topic=key)
        if options is None:
            return Resolved(as_text(value, c.topic, label), topic=key)
        if c.field is Field.LOCATION:
            value = value.split(",")[0]
            # Busca de cidade: "São Paulo, São Paulo, Brazil" entre outras parecidas.
            home = [
                o
                for o in options
                if fold(o).startswith(fold(value)) and re.search(r"bra[sz]il", fold(o))
            ]
            return Resolved(choose_option(value, options) or (home[0] if home else None))
        return Resolved(choose_option(value, options, c.topic), topic=key)
