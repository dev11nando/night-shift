"""De que vaga é um endereço: extrai os identificadores que as fontes usam."""

import base64
import json
import re
from urllib.parse import parse_qs, unquote, urlsplit

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


def job_ids(url: str) -> list[str]:
    """Candidatos a ``external_id``, do mais para o menos específico.

    - ``?gh_jid=123`` (Greenhouse no site da empresa), ``?token=123`` (formulário embutido)
    - ``/jobs/123`` (Greenhouse, Gupy), ``/job/<base64>`` (Gupy: JSON com ``jobId``)
    - UUID no caminho (Lever, Ashby, InHire)
    """
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    path = unquote(parts.path)
    found = [v for key in ("gh_jid", "token") for v in query.get(key, []) if v.isdigit()]
    if m := re.search(r"/job/([A-Za-z0-9+/_-]{8,}={0,2})", path):
        found += _gupy_id(m[1])
    found += re.findall(r"/jobs?/(\d{4,})", path)
    found += re.findall(_UUID, path.lower())
    return list(dict.fromkeys(found))


def _gupy_id(token: str) -> list[str]:
    try:
        raw = base64.urlsafe_b64decode(token.replace("+", "-").replace("/", "_") + "=" * 3)
        data = json.loads(raw)
    except ValueError:
        return []
    return [str(data["jobId"])] if isinstance(data, dict) and data.get("jobId") else []
