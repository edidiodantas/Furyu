"""Registro das fontes de busca: nome no .env -> rótulo na tela -> função de busca.

Para ligar ou desligar fontes, use SEARCH_SOURCES no .env (sem mudar código).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

import httpx

from ipeia_academico.search.arxiv import search_arxiv
from ipeia_academico.search.catalogs import search_crossref, search_oasisbr, search_semantic_scholar
from ipeia_academico.search.core_ac import search_core
from ipeia_academico.search.models import PaperHit
from ipeia_academico.search.openalex import search_openalex

# A ordem define a prioridade na mescla: fontes brasileiras primeiro.
SOURCE_LABELS: dict[str, str] = {
    "oasisbr": "Oasisbr (IBICT)",
    "openalex": "OpenAlex",
    "core": "CORE",
    "arxiv": "arXiv",
    "semantic-scholar": "Semantic Scholar",
    "crossref": "Crossref",
}
DEFAULT_SOURCES: tuple[str, ...] = tuple(SOURCE_LABELS)


class UnknownSourceError(ValueError):
    """Nome de fonte que não existe no registro."""


@dataclass(frozen=True)
class SearchKeys:
    """Credenciais opcionais. Vêm do .env via AppConfig."""

    email: str = ""
    semantic_scholar: str = ""
    openalex: str = ""
    core: str = ""


Runner = Callable[[], list[PaperHit]]


def normalize_sources(names: Iterable[str] | None) -> tuple[str, ...]:
    """Valida e ordena os nomes. None ou vazio = todas as fontes."""
    if names is None:
        return DEFAULT_SOURCES
    wanted = {n.strip().lower() for n in names if n and n.strip()}
    if not wanted:
        return DEFAULT_SOURCES
    unknown = sorted(wanted - set(SOURCE_LABELS))
    if unknown:
        raise UnknownSourceError(
            f"Fonte(s) desconhecida(s): {', '.join(unknown)}. Use: {', '.join(SOURCE_LABELS)}."
        )
    return tuple(n for n in SOURCE_LABELS if n in wanted)


def build_runners(
    query: str,
    sources: Iterable[str] | None,
    keys: SearchKeys,
    *,
    limit: int,
    client: httpx.Client | None,
) -> list[tuple[str, Runner]]:
    """Devolve [(rótulo, função sem argumentos)] na ordem de prioridade."""
    factories: dict[str, Runner] = {
        "oasisbr": lambda: search_oasisbr(query, limit=limit, client=client),
        "openalex": lambda: search_openalex(query, api_key=keys.openalex, limit=limit, client=client),
        "core": lambda: search_core(query, api_key=keys.core, limit=limit, client=client),
        "arxiv": lambda: search_arxiv(query, limit=limit, client=client),
        "semantic-scholar": lambda: search_semantic_scholar(
            query, api_key=keys.semantic_scholar, limit=limit, client=client
        ),
        "crossref": lambda: search_crossref(query, email=keys.email, limit=limit, client=client),
    }
    return [(SOURCE_LABELS[name], factories[name]) for name in normalize_sources(sources)]
