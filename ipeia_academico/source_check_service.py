"""Serviço do botão "Conferir fontes": junta as frases citadas, os trechos e os embeddings.

Não conhece Streamlit. Recebe por injeção a função que calcula embeddings
(o mesmo modelo do acervo) e a que formata uma frase em ABNT, para mostrar a
frase como ela aparece no texto final.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ipeia_academico.source_check import (
    SentenceCheck,
    Thresholds,
    Verdict,
    build_check,
    chunks_from_contexts,
    cited_sentences,
    texts_to_embed,
)

Embed = Callable[[list[str]], Awaitable[list[list[float]]]]
FormatSentence = Callable[[str, Any], str]


class SourceCheckError(RuntimeError):
    """Falha ao calcular a semelhança (modelo de embedding indisponível etc.)."""


@dataclass(frozen=True)
class CheckedSentence:
    check: SentenceCheck
    display: str  # frase com a citação ABNT, como no texto final


@dataclass(frozen=True)
class SourceReport:
    sentences: tuple[CheckedSentence, ...]

    def count(self, verdict: Verdict) -> int:
        return sum(1 for s in self.sentences if s.check.verdict is verdict)

    @property
    def needs_review(self) -> tuple[CheckedSentence, ...]:
        return tuple(s for s in self.sentences if s.check.verdict is not Verdict.SUPPORTED)


class SourceChecker:
    def __init__(
        self, embed: Embed, format_sentence: FormatSentence, thresholds: Thresholds | None = None
    ) -> None:
        self._embed = embed
        self._format_sentence = format_sentence
        self._thresholds = thresholds or Thresholds()

    async def check(self, sessions: Sequence[Any], titles: Sequence[str] = ()) -> SourceReport:
        """Uma sessão por seção (Texto acadêmico) ou uma só (Pergunta, Resumo)."""
        work = []
        for i, session in enumerate(sessions):
            title = titles[i] if i < len(titles) else ""
            chunks = chunks_from_contexts(getattr(session, "contexts", None) or [])
            sentences = cited_sentences(getattr(session, "raw_answer", "") or "", title)
            work.append((session, chunks, sentences))

        texts = list(dict.fromkeys(t for _, c, s in work for t in texts_to_embed(s, c)))
        if not texts:
            return SourceReport(())
        vectors = await self._vectors(texts)

        checked = []
        for session, chunks, sentences in work:
            for sentence in sentences:
                result = build_check(sentence, chunks, vectors, self._thresholds)
                display = self._format_sentence(sentence.raw, session) or sentence.clean
                checked.append(CheckedSentence(result, display))
        return SourceReport(tuple(checked))

    async def _vectors(self, texts: list[str]) -> dict[str, list[float]]:
        try:
            embeddings = await self._embed(texts)
        except Exception as exc:  # noqa: BLE001 (LiteLLM/sentence-transformers têm erros variados)
            raise SourceCheckError(f"Não foi possível calcular a semelhança: {exc}") from exc
        if len(embeddings) != len(texts):
            raise SourceCheckError("O modelo de embedding devolveu uma quantidade inesperada de vetores.")
        return dict(zip(texts, embeddings, strict=True))
