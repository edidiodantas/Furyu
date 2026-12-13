"""OpenAlex: catálogo aberto e mundial (inclui periódicos SciELO e repositórios).

Busca só obras em acesso aberto (`is_oa:true`). Desde 13/02/2026 o OpenAlex
pede chave grátis (`api_key`); sem ela a cota diária é pequena, suficiente só
para testes. A chave vem do .env (OPENALEX_API_KEY), nunca do código.
"""

from __future__ import annotations

import httpx

from ipeia_academico.search.http import MAX_RESULTS, default_headers, http_client
from ipeia_academico.search.models import PaperHit
from ipeia_academico.search.parsing import looks_like_pdf_url

OPENALEX_WORKS = "https://api.openalex.org/works"
_FIELDS = (
    "id,doi,display_name,publication_year,authorships,primary_location,"
    "best_oa_location,open_access,abstract_inverted_index"
)
_DOI_URL_PREFIXES = ("https://doi.org/", "http://doi.org/")


def openalex_abstract(inverted: dict | None, max_chars: int = 500) -> str:
    """Remonta o resumo: o OpenAlex entrega {palavra: [posições]}, não o texto."""
    if not isinstance(inverted, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inverted.items():
        for i in idxs or []:
            if isinstance(i, int):
                positions.append((i, str(word)))
    text = " ".join(w for _, w in sorted(positions))
    return text[:max_chars].strip()


def openalex_authors(authorships: list | None) -> str:
    names = []
    for item in authorships or []:
        name = ((item or {}).get("author") or {}).get("display_name") or ""
        if name:
            names.append(name.replace(",", " ").strip())
    return ", ".join(names[:8])


def _strip_doi(doi: str) -> str:
    doi = (doi or "").strip()
    for prefix in _DOI_URL_PREFIXES:
        if doi.lower().startswith(prefix):
            return doi[len(prefix):]
    return doi


def _pdf_url(item: dict) -> str:
    best = item.get("best_oa_location") or {}
    pdf = (best.get("pdf_url") or "").strip()
    if pdf.startswith(("http://", "https://")):
        return pdf  # o OpenAlex já classificou este link como PDF
    oa_url = ((item.get("open_access") or {}).get("oa_url") or "").strip()
    return oa_url if looks_like_pdf_url(oa_url) else ""


def parse_openalex_work(item: dict) -> PaperHit:
    primary = item.get("primary_location") or {}
    best = item.get("best_oa_location") or {}
    doi = _strip_doi(item.get("doi") or "")
    title = (item.get("display_name") or "Sem título").strip()
    return PaperHit(
        paper_id=str(item.get("id") or doi or title),
        title=title,
        year=item.get("publication_year") if isinstance(item.get("publication_year"), int) else None,
        authors=openalex_authors(item.get("authorships")),
        venue=(((primary.get("source") or {}).get("display_name")) or "").strip(),
        doi=doi,
        abstract=openalex_abstract(item.get("abstract_inverted_index")),
        pdf_url=_pdf_url(item),
        source="openalex",
        landing_url=(best.get("landing_page_url") or primary.get("landing_page_url") or "").strip(),
    )


def search_openalex(
    query: str, *, api_key: str = "", limit: int = 8, client: httpx.Client | None = None
) -> list[PaperHit]:
    q = query.strip()
    if not q:
        return []
    params: dict[str, str | int] = {
        "search": q,
        "filter": "is_oa:true",
        "per_page": max(1, min(limit, MAX_RESULTS)),
        "select": _FIELDS,
    }
    if api_key:
        params["api_key"] = api_key
    with http_client(client, 30.0) as http:
        r = http.get(OPENALEX_WORKS, params=params, headers=default_headers())
        if r.status_code in (401, 403, 409, 429):
            raise RuntimeError(
                f"OpenAlex recusou a busca (HTTP {r.status_code}): cota sem chave esgotada ou chave "
                "inválida. Crie uma chave grátis em openalex.org e coloque em OPENALEX_API_KEY no .env."
            )
        r.raise_for_status()
        payload = r.json()
    return [parse_openalex_work(item) for item in payload.get("results") or [] if isinstance(item, dict)]
