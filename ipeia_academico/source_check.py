"""Conferência de fontes: cada frase citada x o trecho do documento (funções puras).

Como funciona: a IA escreve chaves `pqac-xxxxxxxx` no fim das frases (a
`raw_answer` do PaperQA2). Cada chave aponta para um `Context`, cujo
`text.text` é o trecho original do documento e cujo `text.name` traz as
páginas ("Docname pages 3-4"). Aqui:

1. a resposta é dividida em frases e ficam só as que têm chave;
2. o trecho de cada chave é dividido em passagens (frases do original);
3. a passagem mais parecida com a frase escrita é a "localização" no documento;
4. a semelhança (cosseno dos embeddings, calculados fora daqui) vira um
   veredito: sustentada, parcial ou fraca.

A semelhança é um INDICADOR, não uma prova: frase fiel com outras palavras
pode ter nota baixa e frase errada com as mesmas palavras pode ter nota alta.

Este módulo não altera o texto nem as citações ABNT: só lê.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from ipeia_academico.citations import pages_from_text_name

_KEY_RE = re.compile(r"\bpqac-[a-zA-Z0-9]{8}\b")
# Parênteses que só contêm chaves (e separadores): "(pqac-1, pqac-2)".
_KEY_PAREN_RE = re.compile(r"\(\s*(?:pqac-[a-zA-Z0-9]{8}[\s,;]*)+\)")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÀÇ0-9\"“(])")
MIN_PASSAGE_CHARS = 40
MAX_PASSAGE_CHARS = 600


class Verdict(str, Enum):
    SUPPORTED = "sustentada"
    PARTIAL = "parcial"
    WEAK = "fraca"
    MISSING = "fonte inexistente"


@dataclass(frozen=True)
class Thresholds:
    """Limites do cosseno. Não calibrados: dependem do modelo de embedding."""

    supported: float = 0.70
    partial: float = 0.55

    def __post_init__(self) -> None:
        if not 0.0 < self.partial < self.supported <= 1.0:
            raise ValueError("Use 0 < parcial < sustentada <= 1.")


@dataclass(frozen=True)
class CitedSentence:
    section: str
    raw: str  # frase como a IA escreveu, com as chaves
    clean: str  # frase sem as chaves, usada na comparação
    keys: tuple[str, ...]


@dataclass(frozen=True)
class SourceChunk:
    key: str
    docname: str
    pages: str
    passages: tuple[str, ...]
    source_file: str = ""  # só nos trechos prontos do Indexador (Padrão IPEIA)


@dataclass(frozen=True)
class Evidence:
    key: str
    docname: str
    pages: str
    passage: str
    score: float | None  # None = chave sem trecho (inventada pela IA)
    source_file: str = ""


@dataclass(frozen=True)
class SentenceCheck:
    sentence: CitedSentence
    evidences: tuple[Evidence, ...]
    verdict: Verdict

    @property
    def best_score(self) -> float | None:
        scores = [e.score for e in self.evidences if e.score is not None]
        return max(scores) if scores else None


def split_sentences(text: str) -> list[str]:
    """Frases de um texto, por parágrafo; não quebra dentro de "(pqac-…)."."""
    sentences: list[str] = []
    for paragraph in (text or "").split("\n"):
        paragraph = " ".join(paragraph.split())
        if paragraph:
            sentences += [s.strip() for s in _SENTENCE_END_RE.split(paragraph) if s.strip()]
    return sentences


def strip_keys(sentence: str) -> str:
    text = _KEY_PAREN_RE.sub("", sentence)
    text = _KEY_RE.sub("", text)
    return re.sub(r"\s+([.,;:!?])", r"\1", " ".join(text.split())).strip()


def cited_sentences(raw_answer: str, section: str = "") -> list[CitedSentence]:
    result = []
    for sentence in split_sentences(raw_answer):
        keys = tuple(dict.fromkeys(_KEY_RE.findall(sentence)))
        clean = strip_keys(sentence)
        if keys and clean:
            result.append(CitedSentence(section, sentence, clean, keys))
    return result


def split_passages(text: str) -> tuple[str, ...]:
    """Passagens do trecho original: frases, juntando as muito curtas."""
    passages: list[str] = []
    buffer = ""
    for sentence in split_sentences(text):
        buffer = f"{buffer} {sentence}".strip()
        if len(buffer) >= MIN_PASSAGE_CHARS:
            passages.append(buffer[:MAX_PASSAGE_CHARS])
            buffer = ""
    if buffer:
        if passages and len(buffer) < MIN_PASSAGE_CHARS:
            passages[-1] = f"{passages[-1]} {buffer}"[:MAX_PASSAGE_CHARS]
        else:
            passages.append(buffer[:MAX_PASSAGE_CHARS])
    return tuple(passages)


def chunks_from_contexts(contexts: Iterable[Any]) -> dict[str, SourceChunk]:
    """Mapa chave → trecho original (texto, documento, páginas)."""
    chunks: dict[str, SourceChunk] = {}
    for ctx in contexts or []:
        key = getattr(ctx, "id", "")
        text = getattr(ctx, "text", None)
        docname = getattr(getattr(text, "doc", None), "docname", "") or ""
        if not key or not docname:
            continue
        passages = split_passages(getattr(text, "text", "") or "")
        if not passages:
            continue
        chunks[key] = SourceChunk(
            key,
            docname,
            pages_from_text_name(getattr(text, "name", "")),
            passages,
            str(getattr(text, "source_file", "") or ""),
        )
    return chunks


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    if norm == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm


def best_passage(
    sentence_vec: Sequence[float], passages: Sequence[str], vectors: Mapping[str, Sequence[float]]
) -> tuple[str, float]:
    scored = [(p, cosine(sentence_vec, vectors[p])) for p in passages]
    return max(scored, key=lambda item: item[1])


def classify(evidences: Sequence[Evidence], thresholds: Thresholds) -> Verdict:
    """O melhor trecho decide; chave sem trecho conta como fonte inexistente."""
    if any(e.score is None for e in evidences):
        return Verdict.MISSING
    best = max(e.score for e in evidences)  # type: ignore[type-var]
    if best >= thresholds.supported:
        return Verdict.SUPPORTED
    if best >= thresholds.partial:
        return Verdict.PARTIAL
    return Verdict.WEAK


def build_check(
    sentence: CitedSentence,
    chunks: Mapping[str, SourceChunk],
    vectors: Mapping[str, Sequence[float]],
    thresholds: Thresholds,
) -> SentenceCheck:
    """`vectors` tem o embedding de `sentence.clean` e de cada passagem."""
    evidences = []
    for key in sentence.keys:
        chunk = chunks.get(key)
        if chunk is None:
            evidences.append(Evidence(key, "", "", "", None))
            continue
        passage, score = best_passage(vectors[sentence.clean], chunk.passages, vectors)
        evidences.append(Evidence(key, chunk.docname, chunk.pages, passage, score, chunk.source_file))
    return SentenceCheck(sentence, tuple(evidences), classify(evidences, thresholds))


def texts_to_embed(sentences: Iterable[CitedSentence], chunks: Mapping[str, SourceChunk]) -> list[str]:
    """Textos únicos (frases e passagens dos trechos citados), para uma só chamada."""
    wanted: dict[str, None] = {}
    for sentence in sentences:
        wanted[sentence.clean] = None
        for key in sentence.keys:
            if key in chunks:
                wanted.update(dict.fromkeys(chunks[key].passages))
    return list(wanted)
