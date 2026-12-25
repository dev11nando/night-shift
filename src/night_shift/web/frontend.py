"""Front da Mesa (React, pasta ``frontend/``): compila quando preciso, antes do painel subir.

O resultado vai para ``web/dist`` (fora do git). Sem Node instalado, o painel antigo segue
funcionando e ``/app`` explica o que falta.
"""

import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

DIST = Path(__file__).parent / "dist"
SOURCE = Path(__file__).parents[3] / "frontend"
NOT_BUILT = (
    "<!doctype html><meta charset=utf-8><title>Mesa</title>"
    "<p>A Mesa ainda não foi compilada. Instale o Node LTS e abra o painel de novo.</p>"
    '<p><a href="/">Ir para o painel</a></p>'
)


def find_npm() -> str | None:
    """No Windows, um terminal aberto antes da instalação ainda não tem o npm no PATH."""
    default = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "nodejs" / "npm.cmd"
    return shutil.which("npm") or (str(default) if default.exists() else None)


def is_stale(source: Path, dist: Path) -> bool:
    built = dist / "index.html"
    if not built.exists():
        return True
    files = [f for f in source.iterdir() if f.is_file()]
    files += [f for f in (source / "src").rglob("*") if f.is_file()]
    return max(f.stat().st_mtime for f in files) > built.stat().st_mtime


def _run(args: list[str], cwd: Path) -> None:
    # O diretório do node precisa estar no PATH para o npm.cmd achar os scripts.
    env = {**os.environ, "PATH": f"{Path(args[0]).parent}{os.pathsep}{os.environ['PATH']}"}
    subprocess.run(args, cwd=cwd, env=env, check=True, capture_output=True, timeout=300)


def ensure_built(
    source: Path = SOURCE,
    dist: Path = DIST,
    npm: Callable[[], str | None] = find_npm,
    run: Callable[[list[str], Path], None] = _run,
) -> str | None:
    """Compila se o código mudou. Devolve um aviso para o terminal; nunca impede o painel."""
    if not (source / "package.json").exists() or not is_stale(source, dist):
        return None
    exe = npm()
    if exe is None:
        return "Mesa: Node não encontrado, não deu para compilar. O painel antigo funciona igual."
    try:
        lock, marker = source / "package-lock.json", source / "node_modules" / ".package-lock.json"
        if not marker.exists() or lock.stat().st_mtime > marker.stat().st_mtime:
            run([exe, "ci", "--no-audit", "--no-fund"], source)
        run([exe, "run", "build"], source)
    except (subprocess.SubprocessError, OSError) as e:
        detail = (getattr(e, "stderr", None) or b"").decode("utf-8", "replace").strip()[-600:]
        return f"Mesa: a compilação falhou, o painel antigo funciona igual. {detail or e}"
    return "Mesa compilada."
