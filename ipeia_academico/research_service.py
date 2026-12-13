"""Regra de negócio: indexar documentos no acervo e responder perguntas.

Não conhece Streamlit nem rede. Recebe o repositório, o objeto `Docs` e as
`Settings` por injeção, o que permite testar com dublês.
"""

from __future__ import annotations

import copy
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any

from ipeia_academico.abnt import BibReference, BibReferenceError, build_reference
from ipeia_academico.citations import FormattedAnswer, format_answer, sources_from_contexts
from ipeia_academico.export import extract_answer_text
from ipeia_academico.library import LibraryRepository, ManifestEntry, StoredFile
from ipeia_academico.ready_chunks import (
    ImportSummary,
    ReadyDocument,
    group_documents,
    import_documents,
    read_jsonl,
)

ReadyImporter = Callable[[Any, Sequence[ReadyDocument], Any], Awaitable[ImportSummary]]

MIN_QUESTION_CHARS = 3
MAX_QUESTION_CHARS = 2000


class IndexOutcome(str, Enum):
    ADDED = "added"
    ALREADY_INDEXED = "already_indexed"


@dataclass(frozen=True)
class IndexResult:
    outcome: IndexOutcome
    filename: str
    docname: str


@dataclass(frozen=True)
class AnswerResult:
    """Sessão do PaperQA2 (trechos usados) + texto já com citações ABNT."""

    session: Any
    formatted: FormattedAnswer


class QuestionError(ValueError):
    """Pergunta vazia, curta ou longa demais."""


def build_question(question: str, language: str) -> str:
    """Valida a pergunta e acrescenta a instrução de idioma.

    Os prompts internos do PaperQA2 são em inglês; sem a instrução, modelos
    pequenos tendem a responder em inglês. Fica no fim para pesar pouco na
    busca por similaridade.
    """
    q = " ".join((question or "").split())
    if len(q) < MIN_QUESTION_CHARS:
        raise QuestionError("Digite uma pergunta com pelo menos 3 caracteres.")
    if len(q) > MAX_QUESTION_CHARS:
        raise QuestionError(f"Pergunta longa demais (máximo {MAX_QUESTION_CHARS} caracteres).")
    if language:
        q = f"{q}\n\n(Responda em {language}.)"
    return q


class ResearchService:
    def __init__(
        self,
        repository: LibraryRepository,
        docs: Any,
        settings: Any,
        *,
        citation_uppercase: bool = False,
        rechunker: Any = None,
        ready_importer: ReadyImporter = import_documents,
    ) -> None:
        self._repo = repository
        self._docs = docs
        self._settings = settings
        self._citation_uppercase = citation_uppercase
        # Padrão IPEIA (PAD-02): refaz os trechos do PaperQA2 em até 512 tokens do bge-m3.
        self._rechunker = rechunker
        self._ready_importer = ready_importer

    @property
    def docs(self) -> Any:
        return self._docs

    def new_docs(self) -> Any:
        return self._repo.new_docs()

    def list_documents(self) -> list[ManifestEntry]:
        return sorted(self._repo.load_manifest().values(), key=lambda e: e.added_at)

    def list_entries(self) -> list[tuple[str, ManifestEntry]]:
        """(sha256, entrada) em ordem de inclusão; a chave identifica o arquivo."""
        return sorted(self._repo.load_manifest().items(), key=lambda kv: kv[1].added_at)

    def has_documents(self) -> bool:
        return bool(self._repo.load_manifest())

    def is_indexed(self, sha256: str) -> bool:
        return sha256 in self._repo.load_manifest()

    def store_file(self, original_name: str, data: bytes) -> StoredFile:
        """Valida e grava o arquivo no acervo (sem indexar)."""
        return self._repo.store_file(original_name, data)

    async def add_document(self, path: Path, sha256: str, *, source: str) -> IndexResult:
        """Indexa um arquivo já gravado. Persistência só após sucesso.

        Se a indexação falhar, o arquivo recém-gravado é apagado para não
        deixar lixo em documentos/ nem duplicar o nome no próximo envio.
        """
        manifest = self._repo.load_manifest()
        if sha256 in manifest:
            entry = manifest[sha256]
            return IndexResult(IndexOutcome.ALREADY_INDEXED, entry.filename, entry.docname)

        rechunker = self._rechunker
        add_settings = rechunker.add_settings(self._settings) if rechunker else self._settings
        docname = None
        try:
            docname = await self._docs.aadd(str(path), settings=add_settings)
            if docname is not None and rechunker is not None:
                await rechunker.rechunk(self._docs, docname, self._settings)
        except Exception:
            if docname is not None:
                self._docs.delete(docname=docname)  # não deixa no índice trecho sem embedding
            path.unlink(missing_ok=True)
            raise

        # aadd devolve None quando o PaperQA2 já tem o mesmo conteúdo (dockey).
        if docname is None:
            return IndexResult(IndexOutcome.ALREADY_INDEXED, path.name, "")

        manifest[sha256] = self._repo.new_entry(path.name, docname, source)
        self._repo.save_docs(self._docs)
        self._repo.save_manifest(manifest)
        return IndexResult(IndexOutcome.ADDED, path.name, docname)

    async def import_ready_chunks(self, jsonl_path: Path) -> ImportSummary:
        """Importa os trechos prontos do Indexador RAG sem recortar (PAD-04/05).

        Trabalha numa cópia do acervo: se algo falhar no meio, o acervo fica como estava.
        """
        documents = group_documents(read_jsonl(jsonl_path))
        work = copy.deepcopy(self._docs)
        summary = await self._ready_importer(work, documents, self._settings)
        manifest = self._repo.load_manifest()
        source = f"indexador:{jsonl_path}"
        for document in documents:
            filename = Path(document.source_file).name or document.document_name
            docname = summary.docnames.get(document.document_id, document.document_name)
            entry = self._repo.new_entry(filename, docname, source)
            previous = manifest.get(document.dockey)
            if previous is not None and previous.reference:  # mantém os dados ABNT já informados
                entry = replace(entry, reference=previous.reference)
            manifest[document.dockey] = entry
        self._repo.save_docs(work)
        self._repo.save_manifest(manifest)
        self._docs = work
        return summary

    async def ask(self, question: str, language: str, *, settings: Any = None) -> AnswerResult:
        if not self.has_documents():
            raise QuestionError("O acervo está vazio. Envie ou baixe documentos primeiro.")
        session = await self._docs.aquery(
            build_question(question, language), settings=settings or self._settings
        )
        return AnswerResult(session, self.format_session(session))

    # --- referências ABNT ---------------------------------------------------
    def set_reference(self, sha256: str, data: dict[str, Any]) -> BibReference:
        """Valida e grava os dados bibliográficos de um documento do acervo."""
        reference = build_reference(data)
        self._repo.set_reference(sha256, reference.to_dict())
        return reference

    def references_by_docname(self) -> dict[str, BibReference]:
        refs: dict[str, BibReference] = {}
        for entry in self._repo.load_manifest().values():
            if not entry.reference:
                continue
            try:
                refs[entry.docname] = build_reference(entry.reference)
            except BibReferenceError:
                continue  # dado antigo inválido: tratado como "sem dados ABNT"
        return refs

    def format_session(self, session: Any) -> FormattedAnswer:
        raw = getattr(session, "raw_answer", "") or extract_answer_text(session)
        return self.format_raw(raw, session)

    def format_raw(self, raw: str, session: Any) -> FormattedAnswer:
        """Texto com chaves → ABNT, usando os trechos da sessão (também para uma só frase)."""
        return format_answer(
            raw,
            sources_from_contexts(getattr(session, "contexts", None) or []),
            self.references_by_docname(),
            uppercase=self._citation_uppercase,
        )

    def reset_library(self) -> None:
        self._docs = self._repo.reset()
