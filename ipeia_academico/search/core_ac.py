"""CORE (core.ac.uk): reúne o texto completo de milhares de repositórios abertos do mundo.

A API v3 funciona sem cadastro, com limite de taxa (o site cita cinco pedidos
a cada 10 segundos). Com chave (CORE_API_KEY no .env), ela vai no cabeçalho
Authorization: Bearer. A chave nunca fica no código.
"""

from __future__ import annotations

import httpx

from ipeia_academico.search.http import MAX_RESULTS, default_headers, http_client
from ipeia_academico.search.models import PaperHit
from ipeia_academico.search.parsing import looks_like_pdf_url

CORE_SEARCH = "https://api.core.ac.uk/v3/search/works"


def _year(item: dict) -> int | None:
    year = item.get("yearPublished")
    if isinstance(year, int) and 1000 < year < 3000:
        return year
    published = str(item.get("publishedDate") or "")
    return int(published[:4]) if published[:4].isdigit() else None


def _pdf_url(item: dict) -> str:
    candidates = [item.get("downloadUrl") or "", *(item.get("sourceFulltextUrls") or [])]
    for url in candidates:
        url = str(url).strip()
        if looks_like_pdf_url(url) or url.startswith("https://core.ac.uk/download/"):
            return url
    return ""


def parse_core_work(item: dict) -> PaperHit:
    journals = [str((j or {}).get("title") or "").strip() for j in item.get("journals") or []]
    authors = [str((a or {}).get("name") or "").strip() for a in item.get("authors") or []]
    core_id = str(item.get("id") or "")
    title = (item.get("title") or "Sem título").strip()
    return PaperHit(
        paper_id=f"core:{core_id}" if core_id else (item.get("doi") or title),
        title=title,
        year=_year(item),
        # O CORE repassa o nome como o repositório mandou ("Silva, Ana" ou "Ana Silva").
        authors="; ".join(a for a in authors[:8] if a),
        venue=next((j for j in journals if j), "") or str(item.get("publisher") or "").strip(),
        doi=(item.get("doi") or "").strip(),
        abstract=((item.get("abstract") or "")[:500]).strip(),
        pdf_url=_pdf_url(item),
        source="core",
        landing_url=f"https://core.ac.uk/works/{core_id}" if core_id else "",
    )


def search_core(
    query: str, *, api_key: str = "", limit: int = 8, client: httpx.Client | None = None
) -> list[PaperHit]:
    q = query.strip()
    if not q:
        return []
    headers = default_headers()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    params = {"q": q, "limit": max(1, min(limit, MAX_RESULTS))}
    with http_client(client, 30.0) as http:
        r = http.get(CORE_SEARCH, params=params, headers=headers)
        if r.status_code in (401, 403, 429):
            raise RuntimeError(
                f"CORE recusou a busca (HTTP {r.status_code}): limite sem chave atingido ou chave "
                "inválida. Aguarde alguns segundos ou coloque CORE_API_KEY no .env."
            )
        r.raise_for_status()
        payload = r.json()
    return [parse_core_work(item) for item in payload.get("results") or [] if isinstance(item, dict)]
