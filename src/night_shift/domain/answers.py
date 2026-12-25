"""Banco de respostas: perguntas que se repetem nos formulários e como escolher a opção certa.

Você responde cada assunto uma vez (página Respostas do painel). Aqui fica só a lógica, sem
navegador nem banco: reconhecer o assunto pelo rótulo e, em listas, achar a opção que
corresponde à resposta. Na dúvida (nenhuma opção ou mais de uma), não escolhe: fica para você.
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum

from night_shift.domain.text import contains_term, fold


class Kind(StrEnum):
    YES_NO = "yes_no"  # "sim" | "nao"
    MONEY = "money"  # número em reais por mês
    YEARS = "years"
    CHOICE = "choice"  # uma das ``choices`` do assunto
    TEXT = "text"


@dataclass(frozen=True)
class Topic:
    key: str
    label: str
    kind: Kind
    pattern: str
    help: str = ""
    # valor guardado → regex que reconhece a opção equivalente no formulário
    choices: dict[str, str] = field(default_factory=dict)
    # só vale se o rótulo falar da empresa da vaga ("Já trabalhou no C6 Bank?")
    needs_company: bool = False


YES = r"^(sim|yes)\b"
NO = r"^(nao|no)\b"
_MONTHS = {
    "janeiro": "jan",
    "fevereiro": "fev|feb",
    "março": "mar",
    "abril": "abr|apr",
    "maio": "mai|may",
    "junho": "jun",
    "julho": "jul",
    "agosto": "ago|aug",
    "setembro": "set|sep",
    "outubro": "out|oct",
    "novembro": "nov",
    "dezembro": "dez|dec",
}

# Ordem importa: o primeiro que casar vence. Os padrões leem o rótulo sem acento e minúsculo.
TOPICS: list[Topic] = [
    Topic(
        "sponsorship",
        "Precisa de visto ou patrocínio para trabalhar?",
        Kind.YES_NO,
        r"sponsor|patrocinio|precisa de visto|require a visa",
    ),
    Topic(
        "work_auth",
        "Tem autorização para trabalhar no Brasil?",
        Kind.YES_NO,
        r"authorized to work|autoriza\w* (legal )?(para|de) trabalh|legally (able|allowed)",
    ),
    Topic(
        "previous_salary",
        "Última remuneração (R$ por mês)",
        Kind.MONEY,
        r"(remuneracao|salario) (anterior|atual|mensal fixa)|ultim[oa] (salario|remuneracao)|"
        r"current (salary|compensation)|previous salary",
        help='Escreva "nao informar" para escolher essa opção quando houver.',
    ),
    Topic(
        "salary",
        "Pretensão salarial (R$ por mês, CLT)",
        Kind.MONEY,
        r"pretens\w+ (salarial|de salario)|expectativa salarial|"
        r"(salary|compensation) expectation|(desired|expected) (salary|compensation)",
        help="Vazio = usa os valores do seu perfil, conforme o nível da vaga.",
    ),
    Topic(
        "english",
        "Nível de inglês",
        Kind.CHOICE,
        r"\bingles\b|\blingua inglesa\b|\benglish\b",
        choices={
            "básico": r"\bbasic|beginner|iniciante",
            "intermediário": r"intermediari|intermediate",
            "avançado": r"avancad|advanced",
            "fluente": r"fluen|proficien|nativ",
        },
    ),
    Topic(
        "degree_status",
        "Ensino superior",
        Kind.CHOICE,
        r"nivel de ensino superior|status da sua formacao superior|(possui|tem) curso superior|"
        r"(graduacao|ensino superior) (completa|completo|concluid)",
        choices={
            "completo": r"^(completo|completa|concluid|sim|yes|completed)",
            "em andamento": r"em andamento|cursando|in progress",
            "incompleto": r"incomplet|trancad",
        },
    ),
    Topic(
        "school",
        "Instituição de ensino",
        Kind.TEXT,
        r"^(escola|school|universidade|university|"
        r"nome da (universidade|instituicao|faculdade)|instituicao( de ensino)?)$",
    ),
    Topic("course", "Curso", Kind.TEXT, r"^(disciplina|discipline|curso|field of study)$"),
    Topic(
        "degree",
        "Grau / escolaridade",
        Kind.TEXT,
        r"^(escolaridade|grau( de escolaridade)?|degree)$",
        help="Escreva como aparece na lista do formulário.",
    ),
    Topic(
        "grad_year",
        "Ano de conclusão do curso",
        Kind.TEXT,
        r"ano (da|de) (data de )?(termino|conclusao)|end date year|graduation year",
    ),
    Topic(
        "grad_month",
        "Mês de conclusão do curso",
        Kind.CHOICE,
        r"mes (da|de) (data de )?(termino|conclusao)|end date month",
        choices={k: rf"^({v})" for k, v in _MONTHS.items()},
    ),
    Topic(
        "seniority",
        "Senioridade na última experiência",
        Kind.CHOICE,
        r"\bsenioridade\b|\bseniority\b",
        choices={
            "júnior": r"\bjunior\b|\bjr\b",
            "pleno": r"\bpleno\b|\bmid\b|\bpl\b",
            "sênior": r"\bsenior\b|\bsr\b",
        },
    ),
    Topic(
        "years_experience",
        "Anos de experiência profissional",
        Kind.YEARS,
        r"^(ha )?quantos anos (de experiencia (profissional )?)?(voce )?(possui|tem)"
        r"( de experiencia( profissional)?)?\W*$",
    ),
    Topic(
        "relative",
        "Tem parente trabalhando na empresa?",
        Kind.YES_NO,
        r"parentesco|\bparente|relatives?\b|family member",
        help="Vale para todas as empresas; confira se alguma for exceção.",
    ),
    Topic(
        "referral",
        "Foi indicado por alguém da empresa?",
        Kind.YES_NO,
        r"\bindicad[oa]\b|\bindicacao\b|\breferred\b",
        help="Vale para todas as empresas; se tiver indicação, mude no formulário.",
    ),
    Topic(
        "worked_here",
        "Trabalha ou já trabalhou na empresa ou no grupo?",
        Kind.YES_NO,
        r"ja trabalhou|trabalha atualmente|previously (worked|been employed)|"
        r"(ever|currently) work|agente autonomo",
        needs_company=True,
    ),
    Topic(
        "relocation",
        "Aceita mudar de cidade?",
        Kind.YES_NO,
        r"relocat|mudan\w+ de (cidade|estado)|mudar (de|para)",
    ),
    Topic(
        "onsite",
        "Aceita ir ao escritório (presencial ou híbrido)?",
        Kind.YES_NO,
        r"(disponibilidade|disponivel|aceita|available|able|willing).*"
        r"(presencial|hibrid|escritorio|office|on-?site|hybrid)",
    ),
    Topic(
        "heard_from",
        "Como ficou sabendo da vaga?",
        Kind.CHOICE,
        r"como (voce )?(ficou sabendo|conheceu|soube|encontrou|nos encontrou)|"
        r"how did you (hear|find|learn)",
        choices={
            "site de carreiras da empresa": r"pagina de carreira|site (de carreira|da empresa)|"
            r"careers? (page|site)|company (web)?site",
            "linkedin": r"^linkedin",
            "indicação": r"indicac|referral|amigos, colegas",
        },
    ),
    Topic(
        "meal_card",
        "Bandeira do vale-refeição",
        Kind.TEXT,
        r"\bvr\b|\bva\b|vale.?(refeicao|alimentacao)",
        help='Escreva "não possuo" se não tiver.',
    ),
    Topic(
        "start_date",
        "Quando pode começar?",
        Kind.TEXT,
        r"quando (voce )?(pode|poderia) (come|ini)|"
        r"disponibilidade (de|para) inicio|(notice period|start date|when can you start)",
    ),
    Topic(
        "country",
        "País",
        Kind.CHOICE,
        r"^(pais|country)( de residencia)?$",
        choices={"Brasil": r"^bra[sz]il\b"},
    ),
    Topic(
        "state",
        "Estado",
        Kind.TEXT,
        r"^(estado|state|uf)( de residencia| onde (voce )?(mora|reside))?$",
    ),
]
BY_KEY = {t.key: t for t in TOPICS}

# Só vale se a resposta anterior foi "sim" ("Se sim, informe o e-mail de quem te indicou").
CONDITIONAL = re.compile(
    r"^(se|if)\b|\b(se|caso) (sim|marcou)|^caso (voce )?(tenha|necessite|precise|seja)|"
    r"indique tambem|que te indicou"
)


def match_topic(norm_label: str, company: str | None = None) -> Topic | None:
    """``norm_label``: rótulo sem acento, minúsculo e sem asterisco."""
    for t in TOPICS:
        if not re.search(t.pattern, norm_label):
            continue
        if t.needs_company and not _mentions_company(norm_label, company):
            continue
        return t
    return None


def _mentions_company(norm: str, company: str | None) -> bool:
    if re.search(
        r"\b(aqui|conosco|com a gente|n[oa]ssa empresa|nesta empresa|(do|no) grupo|for us)\b", norm
    ):
        return True
    return bool(company) and contains_term(norm, fold(company).split()[0])


def question_key(norm_label: str) -> str:
    """Chave de uma resposta sua para uma pergunta específica (fora dos assuntos)."""
    return "q:" + re.sub(r"\W+", " ", norm_label).strip()[:180]


# ------------------------------------------------------------------ valor → texto/opção

_NUMBER = re.compile(r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?\s*(mil\b|k\b)?")
_DECLINE = re.compile(r"nao (gostaria|quero|desejo) .*informar|prefiro nao|prefer not")


def parse_number(text: str) -> int | None:
    m = _NUMBER.search(fold(text))
    return int(m.group(1).replace(".", "")) * (1000 if m.group(2) else 1) if m else None


def _range(option: str) -> tuple[float, float] | None:
    text = fold(option)
    nums = [int(a.replace(".", "")) * (1000 if k else 1) for a, k in _NUMBER.findall(text)]
    if len(nums) >= 2:
        return nums[0], nums[1]
    if len(nums) == 1:
        if re.search(r"\b(acima|mais|a partir|above|over|more)\b|\+", text):
            return nums[0], float("inf")
        if re.search(r"\b(ate|menos|abaixo|up to|less|under|below)\b", text):
            return 0, nums[0]
        return nums[0], nums[0]
    return None


def _only(matches: list[str]) -> str | None:
    return matches[0] if len(matches) == 1 else None


def choose_option(value: str, options: list[str], topic: Topic | None = None) -> str | None:
    """A opção que corresponde à resposta, ou None se não der para ter certeza."""
    want = fold(value).strip()
    exact = [o for o in options if fold(o).strip() == want]
    if exact:
        return exact[0]
    kind = topic.kind if topic else Kind.TEXT

    if kind in (Kind.MONEY, Kind.YEARS):
        number = parse_number(value)
        if number is None:
            return (
                _only([o for o in options if _DECLINE.search(fold(o))]) if "nao" in want else None
            )
        fits = [(r[0], o) for o in options if (r := _range(o)) and r[0] <= number <= r[1]]
        # Valor na divisa de duas faixas ("até 6.000" e "de 6.000 a 7.000"): a de cima.
        return max(fits)[1] if fits else None

    if kind is Kind.YES_NO:
        hits = [o for o in options if re.search(YES if want == "sim" else NO, fold(o).strip())]
        # "Sim" e "Sim, como terceiro": só a resposta pura serve.
        return _only(hits) or _only([o for o in hits if len(fold(o).split()) == 1])

    if kind is Kind.CHOICE and topic:
        pattern = next((p for v, p in topic.choices.items() if fold(v) == want), None)
        if pattern:
            return _only([o for o in options if re.search(pattern, fold(o).strip())])

    return _only([o for o in options if contains_term(o, value) or contains_term(value, o)])


def as_text(value: str, topic: Topic | None, label: str) -> str:
    """Como escrever a resposta num campo de texto livre."""
    if topic is None:
        return value
    if topic.kind is Kind.MONEY and (n := parse_number(value)) is not None:
        return "R$ " + f"{n:,}".replace(",", ".")
    if topic.kind is Kind.YES_NO:
        english = re.search(r"\b(you|your|are|have|do|the)\b", fold(label))
        return (
            {"sim": "Yes", "nao": "No"}[value] if english else {"sim": "Sim", "nao": "Não"}[value]
        )
    return value


def clean_value(topic: Topic, raw: str) -> str:
    """Valida o que veio do painel. Vazio apaga a resposta; ``ValueError`` se não serve."""
    value = " ".join(raw.split())
    if not value:
        return ""
    if topic.kind is Kind.YES_NO:
        if fold(value) not in ("sim", "nao"):
            raise ValueError("responda sim ou não")
        return fold(value)
    if topic.kind is Kind.CHOICE:
        for choice in topic.choices:
            if fold(choice) == fold(value):
                return choice
        raise ValueError("escolha uma das opções")
    if topic.kind in (Kind.MONEY, Kind.YEARS):
        if topic.key == "previous_salary" and fold(value) == "nao informar":
            return "nao informar"
        number = parse_number(value)
        if number is None:
            raise ValueError("escreva um número")
        return str(number)
    return value[:300]


def from_option(topic: Topic, option: str) -> str | None:
    """O caminho inverso: você escolheu esta opção num formulário; o que isso responde para o
    assunto em geral? None quando a opção não diz tudo (uma faixa salarial, por exemplo)."""
    text = fold(option).strip()
    if topic.kind is Kind.YES_NO:
        if len(text.split()) > 1:
            return None
        return "sim" if re.search(YES, text) else "nao" if re.search(NO, text) else None
    if topic.kind is Kind.CHOICE:
        return _only([v for v, p in topic.choices.items() if re.search(p, text)])
    if topic.key == "previous_salary" and _DECLINE.search(text):
        return "nao informar"
    return None
