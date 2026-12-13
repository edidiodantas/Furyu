"""Mescla os resultados de várias fontes (funções puras)."""

from __future__ import annotations

from dataclasses import replace

from ipeia_academico.search.models import PaperHit
from ipeia_academico.search.parsing import normalized_title

# Títulos curtos ("Editorial", "Apresentação") repetem entre artigos diferentes.
_MIN_TITLE_KEY = 20


def _keys(hit: PaperHit) -> list[str]:
    keys = []
    if hit.doi.strip():
        keys.append("doi:" + hit.doi.strip().lower())
    title = normalized_title(hit.title)
    if len(title) >= _MIN_TITLE_KEY:
        keys.append("t:" + title)
    if not keys and hit.paper_id.strip():
        keys.append("id:" + hit.paper_id.strip().lower())
    return keys


def _fill_gaps(kept: PaperHit, other: PaperHit) -> PaperHit:
    """Completa o resultado mantido com o que só a outra fonte trouxe."""
    changes = {}
    for field in ("pdf_url", "doi", "abstract", "landing_url", "authors", "venue"):
        if not getattr(kept, field) and getattr(other, field):
            changes[field] = getattr(other, field)
    if kept.year is None and other.year is not None:
        changes["year"] = other.year
    return replace(kept, **changes) if changes else kept


def interleave(groups: list[list[PaperHit]]) -> list[PaperHit]:
    """Alterna as fontes (1º de cada, depois 2º de cada...) para nenhuma dominar o topo."""
    out: list[PaperHit] = []
    longest = max((len(g) for g in groups), default=0)
    for i in range(longest):
        for group in groups:
            if i < len(group):
                out.append(group[i])
    return out


def merge_hits(groups: list[list[PaperHit]], max_total: int) -> list[PaperHit]:
    """Intercala, remove duplicados (mesmo DOI ou mesmo título) e limita o total.

    O duplicado não some sem deixar nada: se trouxe PDF/DOI/resumo que faltava,
    isso passa para o resultado mantido.
    """
    merged: list[PaperHit] = []
    index: dict[str, int] = {}
    for hit in interleave(groups):
        keys = _keys(hit)
        pos = next((index[k] for k in keys if k in index), None)
        if pos is None:
            pos = len(merged)
            merged.append(hit)
        else:
            merged[pos] = _fill_gaps(merged[pos], hit)
        for k in _keys(merged[pos]) + keys:
            index.setdefault(k, pos)
    return merged[: max(0, max_total)]
