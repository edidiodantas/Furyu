"""Recorte dos documentos enviados em trechos de até 512 tokens (Padrão IPEIA, PAD-02).

O PaperQA2 recorta por caracteres (5000 por padrão), o que passa do tamanho que o
bge-m3 representa bem. Aqui cada trecho do PaperQA2 é refeito em janelas de
`max_tokens` tokens com sobreposição de `overlap`, contadas com o tokenizador do
próprio modelo de embedding. O nome do trecho ("Silva2020 pages 3-4") é mantido,
então as citações com página continuam funcionando.

Os trechos prontos do Indexador RAG não passam por aqui (PAD-04): veja `ready_chunks.py`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

# Encoder: texto -> posições (início, fim) de cada token no texto, sem tokens especiais.
Encoder = Callable[[str], Sequence[tuple[int, int]]]

DEFAULT_CHUNK_TOKENS = 512
DEFAULT_CHUNK_OVERLAP = 64


class ChunkingError(ValueError):
    """Parâmetros de recorte inválidos."""


def validate_window(max_tokens: int, overlap: int) -> None:
    if max_tokens < 1:
        raise ChunkingError("O tamanho do trecho deve ser de pelo menos 1 token.")
    if not 0 <= overlap < max_tokens:
        raise ChunkingError(
            f"A sobreposição ({overlap}) deve ser menor que o tamanho do trecho ({max_tokens})."
        )


def token_windows(
    text: str, offsets: Sequence[tuple[int, int]], max_tokens: int, overlap: int
) -> list[str]:
    """Corta `text` em janelas de até `max_tokens` tokens, com `overlap` repetidos.

    `offsets` são as posições de cada token no texto. O corte sempre cai numa
    fronteira de token, então nenhuma palavra é partida no meio de um token.
    """
    validate_window(max_tokens, overlap)
    if len(offsets) <= max_tokens:
        return [text] if text.strip() else []
    step = max_tokens - overlap
    pieces: list[str] = []
    start = 0
    while start < len(offsets):
        end = min(start + max_tokens, len(offsets))
        piece = text[offsets[start][0] : offsets[end - 1][1]].strip()
        if piece:
            pieces.append(piece)
        if end == len(offsets):
            break
        start += step
    return pieces


def load_hf_encoder(tokenizer_name: str, *, local_files_only: bool = False) -> Encoder:
    """Tokenizador do Hugging Face. Usa o cache local (HF_HOME); com HF_HUB_OFFLINE=1
    ou `local_files_only=True` não acessa a rede."""
    # import tardio: só quem indexa precisa
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer

    path = hf_hub_download(tokenizer_name, "tokenizer.json", local_files_only=local_files_only)
    tokenizer = Tokenizer.from_file(path)

    def encode(text: str) -> Sequence[tuple[int, int]]:
        return tokenizer.encode(text, add_special_tokens=False).offsets

    return encode


def count_tokens(encode: Encoder, text: str) -> int:
    return len(encode(text))


def split_texts(texts: Sequence[Any], encode: Encoder, max_tokens: int, overlap: int) -> list[Any]:
    """Cópias dos `Text` do PaperQA2, cada uma com até `max_tokens` tokens."""
    result: list[Any] = []
    for text in texts:
        for piece in token_windows(text.text, encode(text.text), max_tokens, overlap):
            result.append(text.model_copy(update={"text": piece, "embedding": None}))
    return result


class TokenRechunker:
    """Refaz os trechos de um documento recém-adicionado ao `Docs`."""

    def __init__(
        self,
        encoder_factory: Callable[[], Encoder],
        *,
        max_tokens: int = DEFAULT_CHUNK_TOKENS,
        overlap: int = DEFAULT_CHUNK_OVERLAP,
    ) -> None:
        validate_window(max_tokens, overlap)
        self._encoder_factory = encoder_factory
        self._encode: Encoder | None = None
        self.max_tokens = max_tokens
        self.overlap = overlap

    @property
    def encode(self) -> Encoder:
        if self._encode is None:  # carrega o tokenizador só na primeira indexação
            self._encode = self._encoder_factory()
        return self._encode

    def add_settings(self, settings: Any) -> Any:
        """Settings para o `aadd`: adia o embedding (os trechos ainda serão refeitos)."""
        copy = settings.model_copy(deep=True)
        copy.parsing.defer_embedding = True
        return copy

    async def rechunk(self, docs: Any, docname: str, settings: Any) -> int:
        """Troca os trechos de `docname` por trechos de até `max_tokens`; devolve quantos ficaram."""
        doc = next((d for d in docs.docs.values() if d.docname == docname), None)
        if doc is None:
            raise ChunkingError(f"Documento {docname!r} não está no acervo.")
        old = [t for t in docs.texts if t.doc.dockey == doc.dockey]
        new = split_texts(old, self.encode, self.max_tokens, self.overlap)
        if not new:
            raise ChunkingError(f"Nenhum texto extraído de {docname!r}.")
        # Por docname: apagar só por dockey deixaria o nome ocupado (o PaperQA2 renomearia).
        docs.delete(docname=docname)
        docs.deleted_dockeys.discard(doc.dockey)
        docs.texts_index.clear()  # o índice vetorial é refeito na próxima busca
        await docs.aadd_texts(new, doc, settings=settings)
        return len(new)
