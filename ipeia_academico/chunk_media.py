"""Imagens dos trechos citados na resposta (Padrão IPEIA, PAD-03).

Os trechos vindos do Indexador RAG levam as listas `figure_files`,
`formula_image_files` e `image_files` (caminhos absolutos). Aqui escolhemos os
trechos realmente citados na resposta e juntamos as imagens deles, sem repetir.
Fórmula aparece só como imagem.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Ordem na tela: figuras e tabelas, depois fórmulas, depois as imagens de página.
_FIELDS = (
    ("figure_files", "Figura/tabela"),
    ("formula_image_files", "Fórmula"),
    ("image_files", "Imagem"),
)
_KEY_RE = re.compile(r"\bpqac-[a-zA-Z0-9]{8}\b")


@dataclass(frozen=True)
class ChunkImage:
    path: Path
    kind: str


@dataclass(frozen=True)
class ChunkImages:
    """Imagens de um trecho citado."""

    title: str  # "Silva2020 pages 3-4"
    images: tuple[ChunkImage, ...]
    missing: tuple[str, ...]  # caminhos citados que não existem no disco


def images_of_text(text: Any, exists: Callable[[Path], bool] = Path.is_file) -> ChunkImages:
    images: list[ChunkImage] = []
    missing: list[str] = []
    seen: set[str] = set()
    for field, kind in _FIELDS:
        for raw in getattr(text, field, None) or ():
            if not raw or raw in seen:
                continue
            seen.add(raw)
            path = Path(raw)
            if exists(path):
                images.append(ChunkImage(path, kind))
            else:
                missing.append(raw)
    return ChunkImages(getattr(text, "name", "") or "", tuple(images), tuple(missing))


def cited_contexts(session: Any) -> list[Any]:
    """Contextos citados na resposta; sem chave de citação, todos os usados."""
    contexts = list(getattr(session, "contexts", None) or [])
    raw = getattr(session, "raw_answer", "") or ""
    cited_ids = set(_KEY_RE.findall(raw))
    if not cited_ids:
        return contexts
    return [c for c in contexts if getattr(c, "id", "") in cited_ids]


def cited_images(
    sessions: Sequence[Any] | Iterable[Any], exists: Callable[[Path], bool] = Path.is_file
) -> list[ChunkImages]:
    """Imagens de cada trecho citado, sem repetir trecho nem imagem já mostrada."""
    result: list[ChunkImages] = []
    shown: set[Path] = set()
    seen_texts: set[str] = set()
    for session in sessions:
        for ctx in cited_contexts(session):
            text = getattr(ctx, "text", None)
            if text is None:
                continue
            key = getattr(text, "chunk_id", None) or (
                f"{getattr(text, 'name', '')}|{getattr(text, 'text', '')}"
            )
            if key in seen_texts:
                continue
            seen_texts.add(key)
            found = images_of_text(text, exists)
            fresh = tuple(i for i in found.images if i.path not in shown)
            shown.update(i.path for i in fresh)
            if fresh or found.missing:
                result.append(ChunkImages(found.title, fresh, found.missing))
    return result
