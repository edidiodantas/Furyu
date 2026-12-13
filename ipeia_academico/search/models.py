"""Modelo de resultado de busca."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PaperHit:
    paper_id: str
    title: str
    year: int | None
    authors: str
    venue: str
    doi: str
    abstract: str
    pdf_url: str
    source: str  # oasisbr | scielo | openalex | core | arxiv | semantic-scholar | crossref (+unpaywall)
    # Página do artigo no site de origem. Serve para achar a coleção SciELO
    # certa (scielo.br, scielo.org.mx...) ao montar o link do PDF.
    landing_url: str = ""

    @property
    def has_open_pdf(self) -> bool:
        return bool(self.pdf_url)
