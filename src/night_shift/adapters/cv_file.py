"""Grava um CV editado no YAML dele, mexendo só no que mudou e mantendo os comentários."""

import hashlib
import textwrap
from collections.abc import MutableMapping
from pathlib import Path

import yaml as pyyaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString, FoldedScalarString

from night_shift.adapters.yaml_file import replace_yaml
from night_shift.config import ConfigError, CVMaster, load_cv
from night_shift.domain.cv import clean_cv, one_line

WIDTH = 100
# O que identifica um item de cada lista: serve para achar o mesmo item depois de mudar a ordem.
KEYS = {"experiences": "company", "projects": "name", "education": "school",
        "languages": "name", "bullets": "id"}  # fmt: skip


def cv_version(path: Path) -> str:
    """Muda sempre que o arquivo muda: evita gravar por cima do que você editou fora da tela."""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _same(a, b) -> bool:
    """Igual sem ligar para quebra de linha, que no YAML é só diagramação."""
    if isinstance(a, str) and isinstance(b, str):
        return one_line(a) == one_line(b)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    return a == b


def _short(text: str) -> str:
    """Põe aspas quando, sem elas, o texto seria lido como número, data, sim/não ou mapa."""
    try:
        plain = pyyaml.safe_load(text) == text
    except pyyaml.YAMLError:
        plain = False
    return text if plain else DoubleQuotedScalarString(text)


def _text(text: str, current: object) -> str:
    """Texto longo vai em bloco (``>-``), quebrado em linhas, como no resto do arquivo."""
    if len(text) <= WIDTH - 20 and not isinstance(current, FoldedScalarString):
        return _short(text)
    folded = FoldedScalarString(text)
    end, folds = 0, []
    lines = textwrap.wrap(text, WIDTH - 10, break_long_words=False, break_on_hyphens=False)
    for line in lines[:-1]:
        end += len(line)
        folds.append(end)
        end += 1
    folded.fold_pos = folds
    if (comment := getattr(current, "comment", None)) is not None:
        folded.comment = comment  # linha em branco ou comentário logo depois do bloco
    return folded


def _node(value):
    if isinstance(value, dict):
        node = CommentedMap()
        _merge(node, {}, value)
        return node
    if isinstance(value, list):
        node = CommentedSeq(_node(v) if isinstance(v, dict) else _short(v) for v in value)
        if value and not isinstance(value[0], dict) and all(len(v) < 30 for v in value):
            node.fa.set_flow_style()
        return node
    return _text(value, None)


def _merge(target: MutableMapping, old: dict, new: dict) -> None:
    for key in old.keys() - new.keys():
        target.pop(key, None)
    for key, value in new.items():
        if key in old and _same(old[key], value):
            continue
        current = target.get(key)
        if isinstance(value, dict) and isinstance(current, MutableMapping):
            _merge(current, old.get(key, {}), value)
        elif isinstance(value, list) and isinstance(current, CommentedSeq):
            if key in KEYS:
                _merge_items(current, old[key], value, KEYS[key])
            else:
                current[:] = [_short(v) for v in value]
        elif isinstance(value, str):
            target[key] = _text(value, current)
        else:
            target[key] = _node(value)


def _merge_items(seq: CommentedSeq, old: list[dict], new: list[dict], key: str) -> None:
    """Reaproveita o bloco de cada item que continua; sem o mesmo nome, vale a posição."""
    free = dict(enumerate(old))
    match: dict[int, int] = {}
    for i, item in enumerate(new):
        found = next((j for j, o in free.items() if _same(o[key], item[key])), None)
        if found is not None:
            match[i] = found
            del free[found]
    if key != "id" and len(old) == len(new):  # empresa renomeada, por exemplo
        match |= {i: i for i in range(len(new)) if i not in match and i in free}
    nodes = []
    for i, item in enumerate(new):
        if i in match:
            node = seq[match[i]]
            _merge(node, old[match[i]], item)
        else:
            node = _node(item)
        nodes.append(node)
    seq[:] = nodes


def save_cv(path: Path, cv: CVMaster) -> None:
    """``cv`` já passou pelo ``clean_cv``."""
    old = load_cv(path).model_dump(exclude_none=True)
    new = cv.model_dump(exclude_none=True)
    if _same(old, new):
        return
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = WIDTH
    yaml.indent(mapping=2, sequence=4, offset=2)
    original = path.read_text(encoding="utf-8")
    data = yaml.load(original) or CommentedMap()
    _merge(data, old, new)

    def check(draft: Path) -> None:
        if clean_cv(load_cv(draft)) != cv:
            raise ConfigError("o arquivo gravado não bate com o que você pediu")

    replace_yaml(path, yaml, data, original, check)
