"""arXiv: preprints abertos (exatas, computação, física, economia...), quase todos em inglês.

Termos de uso da API: no máximo 1 pedido a cada 3 segundos e uma conexão por
vez (https://info.arxiv.org/help/api/tou.html). O `_Throttle` garante isso
dentro do processo, mesmo com as fontes consultadas em paralelo.
"""

from __future__ import annotations

import re
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable

import httpx

from ipeia_academico.search.http import MAX_RESULTS, USER_AGENT, http_client
from ipeia_academico.search.models import PaperHit

ARXIV_QUERY = "https://export.arxiv.org/api/query"
MIN_INTERVAL_S = 3.0
_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
_WORD_RE = re.compile(r"[\w-]+", re.UNICODE)


class _Throttle:
    """Espaça os pedidos ao arXiv (regra dos 3 s)."""

    def __init__(self, interval: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._interval = interval
        self._clock = clock
        self._lock = threading.Lock()
        self._last = float("-inf")

    def wait(self, sleep: Callable[[float], None] = time.sleep) -> None:
        with self._lock:
            delay = self._last + self._interval - self._clock()
            if delay > 0:
                sleep(delay)
            self._last = self._clock()


_throttle = _Throttle(MIN_INTERVAL_S)


def arxiv_search_query(query: str) -> str:
    """Todas as palavras em qualquer campo: `all:a AND all:b`."""
    words = _WORD_RE.findall(query or "")
    return " AND ".join(f"all:{w}" for w in words[:12])


def _text(node: ET.Element, path: str) -> str:
    found = node.find(path, _NS)
    return " ".join((found.text or "").split()) if found is not None else ""


def parse_arxiv_feed(xml_text: str) -> list[PaperHit]:
    """Converte o Atom do arXiv em PaperHit. Levanta ValueError se o XML for inválido."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"resposta do arXiv inválida: {exc}") from exc
    hits: list[PaperHit] = []
    for entry in root.findall("a:entry", _NS):
        abs_url = _text(entry, "a:id")
        pdf_url = ""
        for link in entry.findall("a:link", _NS):
            if link.get("title") == "pdf" and (link.get("href") or "").startswith("http"):
                pdf_url = link.get("href", "").replace("http://", "https://", 1)
                break
        published = _text(entry, "a:published")
        year = int(published[:4]) if published[:4].isdigit() else None
        authors = [_text(a, "a:name") for a in entry.findall("a:author", _NS)]
        hits.append(
            PaperHit(
                paper_id=abs_url or _text(entry, "a:title"),
                title=_text(entry, "a:title") or "Sem título",
                year=year,
                authors=", ".join(a for a in authors[:8] if a),
                venue="arXiv (preprint)",
                doi=_text(entry, "arxiv:doi"),
                abstract=_text(entry, "a:summary")[:500],
                pdf_url=pdf_url,
                source="arxiv",
                landing_url=abs_url,
            )
        )
    return hits


def search_arxiv(
    query: str,
    *,
    limit: int = 8,
    client: httpx.Client | None = None,
    throttle: _Throttle | None = None,
) -> list[PaperHit]:
    search_query = arxiv_search_query(query)
    if not search_query:
        return []
    params = {"search_query": search_query, "start": 0, "max_results": max(1, min(limit, MAX_RESULTS))}
    (throttle or _throttle).wait()
    with http_client(client, 30.0) as http:
        r = http.get(ARXIV_QUERY, params=params, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        return parse_arxiv_feed(r.text)
