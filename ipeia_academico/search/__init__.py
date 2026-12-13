"""Busca acadêmica pública (sem login), só em fontes legais de acesso aberto.

As fontes são consultadas em paralelo e os resultados são mesclados:
Oasisbr (IBICT): artigos, teses e repositórios brasileiros (inclui SciELO Brasil).
OpenAlex: catálogo mundial aberto, filtrado para obras em acesso aberto.
CORE: texto completo de repositórios abertos do mundo todo.
arXiv: preprints (exatas, computação, física, economia).
Semantic Scholar / Crossref: metadados internacionais.
Unpaywall: tenta o PDF legal em acesso aberto (precisa de e-mail de contato).
SciELO: PDF pelo PID, no site da coleção do artigo.
Não baixa artigo fechado (paywall).

Todas as funções de rede aceitam `client` (httpx.Client) injetado, para teste.
"""

from ipeia_academico.search.download import download_pdf, safe_pdf_filename
from ipeia_academico.search.http import SearchError, UnpaywallEmailError
from ipeia_academico.search.models import PaperHit
from ipeia_academico.search.service import resolve_pdf_url, search_academic
from ipeia_academico.search.sources import DEFAULT_SOURCES, SOURCE_LABELS, UnknownSourceError

__all__ = [
    "DEFAULT_SOURCES",
    "SOURCE_LABELS",
    "PaperHit",
    "SearchError",
    "UnknownSourceError",
    "UnpaywallEmailError",
    "download_pdf",
    "resolve_pdf_url",
    "safe_pdf_filename",
    "search_academic",
]
