"""Grava as preferências no ``profile.yaml`` sem perder os seus comentários."""

from collections.abc import MutableMapping
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from night_shift.adapters.yaml_file import replace_yaml
from night_shift.config import ConfigError, Preferences, Profile, load_profile


def _plain(value):
    return value.model_dump(mode="json", exclude_none=True)


def _merge(target: MutableMapping, old: dict, new: dict) -> None:
    """Escreve só o que mudou: o que você não tocou fica igual no arquivo, com comentário."""
    for key in old.keys() - new.keys():
        target.pop(key, None)
    for key, value in new.items():
        if old.get(key) == value:
            continue
        current = target.get(key)
        if isinstance(value, dict):
            if not isinstance(current, MutableMapping):
                target[key] = current = CommentedMap(old.get(key, {}))
            _merge(current, old.get(key, {}), value)
        elif isinstance(value, list) and isinstance(current, CommentedSeq):
            current[:] = value
        elif isinstance(value, list):
            target[key] = seq = CommentedSeq(value)
            seq.fa.set_flow_style()
        else:
            target[key] = value


def save_preferences(path: Path, preferences: Preferences) -> Profile:
    """Troca ``preferences`` no arquivo, guarda a versão anterior ao lado e devolve o novo."""
    before = load_profile(path)
    old, new = _plain(before.preferences), _plain(preferences)
    if old == new:
        return before
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096  # não quebra linha que você escreveu inteira
    original = path.read_text(encoding="utf-8")
    data = yaml.load(original)
    if data.get("preferences") is None:
        data["preferences"] = CommentedMap()
    _merge(data["preferences"], old, new)

    def check(draft: Path) -> None:
        if _plain(load_profile(draft).preferences) != new:
            raise ConfigError("o arquivo gravado não bate com o que você pediu")

    replace_yaml(path, yaml, data, original, check)
    return load_profile(path)
