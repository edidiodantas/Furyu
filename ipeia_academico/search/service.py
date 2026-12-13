"""Orquestra a busca: fontes em paralelo + mescla + Unpaywall."""

from __future__ import annotations

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

import httpx

from ipeia_academico.search.http import SearchError
from ipeia_academico.search.merge import merge_hits
from ipeia_academico.search.models import PaperHit
from ipeia_academico.search.parsing import (
    SCIELO_BRASIL_DOI_PREFIX,
    SCIELO_BRASIL_HOST,
    looks_like_pdf_url,
    scielo_host,
    scielo_pdf_url,
    scielo_pid,
)
from ipeia_academico.search.sources import Runner, SearchKeys, build_runners
from ipeia_academico.search.unpaywall import attach_unpaywall_pdfs, unpaywall_pdf_url

DEFAULT_MAX_TOTAL = 30
# Erros esperados de uma fonte: rede, HTTP, JSON/XML inválido, limite de taxa.
_SOURCE_ERRORS = (httpx.HTTPError, RuntimeError, ValueError)

SourceResult = tuple[str, list[PaperHit], str]  # (rótulo, resultados, erro)


def _run_one(name: str, run: Runner) -> SourceResult:
    try:
        return name, run(), ""
    except _SOURCE_ERRORS as exc:
        return name, [], f"{name} indisponível ({exc})"


def _run_all(runners: list[tuple[str, Runner]]) -> list[SourceResult]:
    """Consulta todas as fontes ao mesmo tempo; a resposta segue a ordem de prioridade."""
    if not runners:
        return []
    with ThreadPoolExecutor(max_workers=len(runners), thread_name_prefix="busca") as pool:
        futures = [pool.submit(_run_one, name, run) for name, run in runners]
        return [f.result() for f in futures]


def _note(results: list[SourceResult], extra_warning: str) -> str:
    counts = " · ".join(f"{name}: {len(hits)}" for name, hits, _ in results if hits)
    warnings = [err for _, _, err in results if err]
    if extra_warning:
        warnings.append(extra_warning)
    if warnings:
        return f"{counts} · avisos: {'; '.join(warnings)}" if counts else "; ".join(warnings)
    return counts


def search_academic(
    query: str,
    *,
    s2_key: str = "",
    email: str = "",
    openalex_key: str = "",
    core_key: str = "",
    sources: Iterable[str] | None = None,
    limit: int = 8,
    max_total: int = DEFAULT_MAX_TOTAL,
    client: httpx.Client | None = None,
) -> tuple[list[PaperHit], str]:
    """Consulta as fontes em paralelo e mescla os resultados.

    Antes era uma cascata: Semantic Scholar e Crossref só entravam se o Oasisbr
    viesse vazio. Retorna (hits, nota_para_a_tela). Só levanta SearchError se
    todas as fontes falharem por erro (e não por simplesmente não acharem
    nada). Nome de fonte inválido levanta UnknownSourceError (ValueError).
    """
    q = (query or "").strip()
    if not q:
        return [], ""

    keys = SearchKeys(email=email, semantic_scholar=s2_key, openalex=openalex_key, core=core_key)
    runners = build_runners(q, sources, keys, limit=limit, client=client)
    results = _run_all(runners)
    if all(err for _, _, err in results):
        raise SearchError("Nenhum catálogo respondeu: " + "; ".join(err for _, _, err in results))

    hits = merge_hits([h for _, h, _ in results], max_total)
    warning = attach_unpaywall_pdfs(hits, email, client=client)
    return hits, _note(results, warning)


def scielo_fallback_url(hit: PaperHit) -> str:
    """PDF da SciELO pelo PID, no site da coleção certa.

    Usa o host que aparece nos links do resultado. Sem host, só supõe a
    SciELO Brasil quando o DOI é dela (10.1590/...). Antes, qualquer PID
    virava link do scielo.br, errado para México, Chile, Portugal etc.
    """
    pid = scielo_pid(hit.doi or "", hit.paper_id, hit.landing_url)
    if not pid:
        return ""
    host = scielo_host(hit.landing_url, hit.pdf_url, hit.paper_id)
    if not host and hit.doi.lower().startswith(SCIELO_BRASIL_DOI_PREFIX):
        host = SCIELO_BRASIL_HOST
    return scielo_pdf_url(pid, host) if host else ""


def resolve_pdf_url(
    hit: PaperHit, contact_email: str, *, client: httpx.Client | None = None
) -> str:
    if hit.pdf_url and looks_like_pdf_url(hit.pdf_url):
        return hit.pdf_url
    if hit.doi:
        url = unpaywall_pdf_url(hit.doi, contact_email, client=client)
        if url:
            return url
    return scielo_fallback_url(hit) or hit.pdf_url or ""
