"""Cola do formulário: cada pergunta da vaga com a sua resposta, e como guardar uma nova.

Usado pelo painel (HTML) e pela API da Mesa, para os dois mostrarem e salvarem igual.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, Protocol

from night_shift.domain.answers import BY_KEY, clean_value, from_option, question_key
from night_shift.domain.candidate import Candidate
from night_shift.domain.form_fields import classify, normalize_label

Kind = Literal["ok", "missing", "sensitive", "file"]


class QuestionLike(Protocol):
    label: str
    required: bool
    type: str
    options: list[str] | None


@dataclass(frozen=True)
class GuideRow:
    q: QuestionLike
    value: str | None
    kind: Kind
    key: str
    topic: str | None


class AnswerStore(Protocol):
    def save(self, key: str, label: str, value: str) -> None: ...


class UnknownTopic(Exception):
    """A chave não é de um assunto conhecido nem de uma pergunta."""


class PersonalQuestion(Exception):
    """Pergunta sensível: nunca é guardada."""


def guide_rows(cand: Candidate, questions: Iterable[QuestionLike]) -> list[GuideRow]:
    questions = list(questions)
    has_last = any(normalize_label(q.label) in ("sobrenome", "last name") for q in questions)
    rows = []
    for q in questions:
        r = cand.resolve(q.label, q.options, has_last_name=has_last)
        kind: Kind = (
            "file"
            if q.type == "input_file"
            else "sensitive"
            if r.sensitive
            else "ok"
            if r.value
            else "missing"
        )
        rows.append(GuideRow(q, r.value, kind, question_key(normalize_label(q.label)), r.topic))
    return rows


def save_answer(
    store: AnswerStore, key: str, value: str, label: str = "", topic: str = ""
) -> tuple[str, str]:
    """Guarda (ou apaga, com ``value`` vazio) e devolve (nome, valor gravado).

    ``topic``: a pergunta é de um assunto conhecido. Se a opção escolhida responde o assunto
    todo ("No" para parentesco), vale para todas as empresas; senão, só para essa pergunta.
    ``ValueError``: o valor não serve para o assunto."""
    if topic in BY_KEY and (general := from_option(BY_KEY[topic], value)):
        key, value = topic, general
    known = BY_KEY.get(key)
    if known is None and not key.startswith("q:"):
        raise UnknownTopic(key)
    if known is None and classify(label or key.removeprefix("q:"), [], False).sensitive:
        raise PersonalQuestion(label)
    clean = clean_value(known, value) if known else value.strip()
    store.save(key, known.label if known else label, clean)
    return (known.label if known else "resposta"), clean
