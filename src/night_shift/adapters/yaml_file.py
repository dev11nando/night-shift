"""Troca um YAML pessoal com segurança: confere o novo antes e guarda a versão anterior."""

import io
import os
from collections.abc import Callable
from pathlib import Path

from ruamel.yaml import YAML

BACKUP_SUFFIX = ".bak.yaml"  # config/*.yaml nunca vai para o git


def replace_yaml(
    path: Path, yaml: YAML, data: object, original: str, check: Callable[[Path], None]
) -> None:
    """Grava ``data`` em ``path``. ``check`` relê o rascunho como o resto do sistema lê e levanta
    erro se não for exatamente o que foi pedido; nesse caso o arquivo fica como estava."""
    out = io.StringIO()
    yaml.dump(data, out)
    draft = path.with_name(path.stem + ".tmp.yaml")
    try:
        draft.write_text(out.getvalue(), encoding="utf-8", newline="\n")
        check(draft)
        path.with_name(path.stem + BACKUP_SUFFIX).write_text(
            original, encoding="utf-8", newline="\n"
        )
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)
