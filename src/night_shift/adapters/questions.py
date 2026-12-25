"""Perguntas do formulário de uma vaga, pela API pública do Greenhouse (sem abrir navegador)."""

from dataclasses import dataclass

from night_shift.adapters.sources.http import PoliteClient

_EDUCATION = [
    "Escola",
    "Escolaridade",
    "Disciplina",
    "Mês da data de término",
    "Ano da data de término",
]


@dataclass(frozen=True)
class Question:
    label: str
    required: bool
    type: str  # input_text | textarea | input_file | multi_value_*
    options: list[str] | None = None


def greenhouse_questions(http: PoliteClient, slug: str, external_id: str) -> list[Question]:
    data = http.get_json(
        f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{external_id}", questions="true"
    )
    out = []
    for q in data.get("questions") or []:
        if not q.get("fields"):
            continue
        f = q["fields"][0]
        options = [" ".join(v["label"].split()) for v in f.get("values") or []] or None
        out.append(
            Question(" ".join(q["label"].split()), bool(q.get("required")), f["type"], options)
        )
        # A seção de formação não vem na lista de perguntas, só um aviso de que existe.
        if f["name"] == "resume" and (edu := data.get("education")) not in (
            None,
            "education_hidden",
        ):
            required = edu == "education_required"
            out += [Question(label, required, "input_text") for label in _EDUCATION]
    return out
