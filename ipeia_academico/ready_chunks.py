"""Importador dos trechos prontos do Indexador RAG (Padrão IPEIA, PAD-04/05/06).

Lê o JSONL que o Indexador grava em `~/IPEIA/02_IPEIA_Academico/para_importar/`
(uma linha por trecho: `id`, `text`, `metadata`; imagens e PDFs em `<coleção>_arquivos/`,
com caminhos relativos ao JSONL) e põe os trechos no acervo como
estão, sem recortar de novo: o recorte poderia partir o marcador `[FÓRMULA …]`
e separar o texto das imagens.

Upsert pelo `id`: cada documento do arquivo substitui a versão anterior dele no
acervo, então importar o mesmo arquivo de novo não duplica nada.

Cada trecho guarda nos campos extras do `Text` do PaperQA2: `chunk_id`,
`document_name`, `page_indices`, `pages`, `source_file` e as listas de imagens
(`figure_files`, `formula_image_files`, `image_files`). Os campos extras passam
para os `Context` da resposta, e a tela mostra as imagens do trecho citado.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

IMAGE_FIELDS = ("figure_files", "formula_image_files", "image_files")
DOCKEY_PREFIX = "indexador:"
_DOC_SUFFIXES = (".pdf", ".txt", ".md", ".html", ".docx", ".epub")


class ReadyChunksError(ValueError):
    """Arquivo de trechos prontos fora do formato esperado."""


@dataclass(frozen=True)
class ReadyChunk:
    chunk_id: str
    text: str
    document_id: str
    document_name: str
    chunk_index: int
    page_indices: tuple[int, ...]  # começa em 0, como no pacote do Indexador
    source_file: str
    figure_files: tuple[str, ...]
    formula_image_files: tuple[str | None, ...]
    image_files: tuple[str, ...]

    @property
    def pages(self) -> tuple[int, ...]:
        """Páginas para citar (começam em 1)."""
        return tuple(p + 1 for p in self.page_indices)


@dataclass(frozen=True)
class ReadyDocument:
    document_id: str
    document_name: str
    source_file: str
    chunks: tuple[ReadyChunk, ...]

    @property
    def dockey(self) -> str:
        return f"{DOCKEY_PREFIX}{self.document_id}"


@dataclass(frozen=True)
class ImportSummary:
    documents: int
    chunks: int
    images: int
    replaced: int  # documentos que já estavam no acervo e foram substituídos
    docnames: dict[str, str]  # document_id -> nome usado no acervo


# ---------------------------------------------------------------------------
# Leitura (funções puras)
# ---------------------------------------------------------------------------
def _page_indices(meta: Mapping[str, Any]) -> tuple[int, ...]:
    if "page_indices" in meta:
        return tuple(int(p) for p in meta["page_indices"])
    # O destino "arquivo" do Indexador grava `pages` já começando em 1.
    return tuple(int(p) - 1 for p in meta.get("pages") or ())


def _strings(values: Any, field: str) -> tuple[str, ...]:
    if values is None:
        return ()
    if isinstance(values, str) or not isinstance(values, Iterable):
        raise ReadyChunksError(f"o campo {field} deve ser uma lista")
    return tuple(str(v) for v in values if v)


def _resolver(base: Path | None):
    """Caminho relativo vira absoluto a partir da pasta do JSONL.

    O Indexador (0.13+) copia imagens e PDFs para `<coleção>_arquivos/` ao lado do JSONL e
    grava os caminhos relativos a ele (pasta portátil). A tela abre o caminho guardado no
    acervo, então ele precisa ser absoluto. Caminhos já absolutos (Indexador antigo) ficam.
    """

    def fix(value: str) -> str:
        if base is None or not value:
            return value
        path = Path(value).expanduser()
        return value if path.is_absolute() else str((base / path).resolve())

    return fix


def parse_chunk(row: Mapping[str, Any], base: Path | None = None) -> ReadyChunk:
    fix = _resolver(base)
    try:
        chunk_id = str(row["id"]).strip()
        text = str(row["text"])
        meta = row.get("metadata") or {}
        if not isinstance(meta, Mapping):
            raise ReadyChunksError("metadata deve ser um objeto")
        document_id = str(meta.get("document_id") or meta.get("document_key") or "").strip()
        document_name = str(meta.get("document_name") or meta.get("document_key") or document_id).strip()
        formulas = meta.get("formula_image_files") or []
        chunk = ReadyChunk(
            chunk_id=chunk_id,
            text=text,
            document_id=document_id,
            document_name=document_name,
            chunk_index=int(meta.get("chunk_index", 0)),
            page_indices=_page_indices(meta),
            source_file=fix(str(meta.get("source_file") or "")),
            figure_files=tuple(fix(f) for f in _strings(meta.get("figure_files"), "figure_files")),
            formula_image_files=tuple(fix(str(f)) if f else None for f in formulas),
            image_files=tuple(fix(f) for f in _strings(meta.get("image_files"), "image_files")),
        )
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, ReadyChunksError):
            raise
        raise ReadyChunksError(f"trecho fora do formato: {exc}") from exc
    if not chunk.chunk_id or not chunk.text.strip():
        raise ReadyChunksError("trecho sem id ou sem texto")
    if not chunk.document_id:
        raise ReadyChunksError(f"trecho {chunk.chunk_id} sem metadata.document_id")
    return chunk


def parse_lines(lines: Iterable[str], base: Path | None = None) -> list[ReadyChunk]:
    """Lê as linhas do JSONL; o último trecho com o mesmo id vale (upsert).

    `base`: pasta do JSONL, para os caminhos relativos de imagens e PDFs."""
    by_id: dict[str, ReadyChunk] = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            chunk = parse_chunk(json.loads(line), base)
        except json.JSONDecodeError as exc:
            raise ReadyChunksError(f"linha {number}: JSON inválido ({exc.msg})") from exc
        except ReadyChunksError as exc:
            raise ReadyChunksError(f"linha {number}: {exc}") from exc
        by_id[chunk.chunk_id] = chunk
    return list(by_id.values())


def read_jsonl(path: Path) -> list[ReadyChunk]:
    if not path.is_file():
        raise ReadyChunksError(
            f"Arquivo {path} não encontrado. Gere-o no Indexador RAG (perfil 'ipeia academico', "
            "botão Importar)."
        )
    with path.open(encoding="utf-8") as fh:
        chunks = parse_lines(fh, path.parent)
    if not chunks:
        raise ReadyChunksError(f"{path} não tem trechos.")
    return chunks


def group_documents(chunks: Sequence[ReadyChunk]) -> list[ReadyDocument]:
    groups: dict[str, list[ReadyChunk]] = {}
    for chunk in chunks:
        groups.setdefault(chunk.document_id, []).append(chunk)
    documents = []
    for document_id, items in groups.items():
        items.sort(key=lambda c: c.chunk_index)
        first = items[0]
        documents.append(
            ReadyDocument(document_id, first.document_name, first.source_file, tuple(items))
        )
    return documents


def docname_for(document_name: str) -> str:
    """Nome curto do documento, usado nas chaves de citação ("artigo_silva_2020")."""
    path = Path(document_name)
    stem = path.stem if path.suffix.lower() in _DOC_SUFFIXES else path.name
    name = re.sub(r"[^\w-]+", "_", stem).strip("_")
    return name[:60] or "documento"


def text_name(docname: str, pages: Sequence[int]) -> str:
    """Mesmo formato do PaperQA2: "Docname pages 3-4" (citations.py lê as páginas daqui)."""
    if not pages:
        return docname
    first, last = min(pages), max(pages)
    return f"{docname} pages {first}-{last}" if last != first else f"{docname} pages {first}"


def image_count(chunks: Iterable[ReadyChunk]) -> int:
    files: set[str] = set()
    for c in chunks:
        files.update(c.figure_files)
        files.update(f for f in c.formula_image_files if f)
        files.update(c.image_files)
    return len(files)


# ---------------------------------------------------------------------------
# Gravação no Docs do PaperQA2
# ---------------------------------------------------------------------------
def build_texts(document: ReadyDocument, docname: str) -> tuple[Any, list[Any]]:
    """`Doc` e `Text`s do PaperQA2 com os metadados do Indexador como campos extras.

    Listas viram tuplas: o PaperQA2 calcula hash dos campos extras do `Text`.
    """
    from paperqa.types import Doc, Text

    doc = Doc(docname=docname, dockey=document.dockey, citation=document.document_name)
    texts = [
        Text(
            text=c.text,
            name=text_name(docname, c.pages),
            doc=doc,
            chunk_id=c.chunk_id,
            document_name=c.document_name,
            page_indices=c.page_indices,
            pages=c.pages,
            source_file=c.source_file,
            figure_files=c.figure_files,
            formula_image_files=c.formula_image_files,
            image_files=c.image_files,
        )
        for c in document.chunks
    ]
    return doc, texts


def _unique_docname(docs: Any, wanted: str) -> str:
    name, counter = wanted, 2
    while name in docs.docnames:
        name = f"{wanted}_{counter}"
        counter += 1
    return name


async def import_documents(docs: Any, documents: Sequence[ReadyDocument], settings: Any) -> ImportSummary:
    """Upsert no `Docs`: apaga a versão anterior de cada documento e grava a nova.

    Os embeddings são calculados aqui (modelo das `settings`), sem recortar o texto.
    """
    replaced = 0
    imported_ids: set[str] = set()
    for document in documents:
        imported_ids.update(c.chunk_id for c in document.chunks)
    for document in documents:
        if document.dockey in docs.docs:
            docs.delete(docname=docs.docs[document.dockey].docname)  # libera também o nome
            docs.deleted_dockeys.discard(document.dockey)
            replaced += 1
    # Um id que mudou de documento não pode ficar duplicado.
    docs.texts = [t for t in docs.texts if getattr(t, "chunk_id", None) not in imported_ids]
    docs.texts_index.clear()

    docnames: dict[str, str] = {}
    for document in documents:
        doc, texts = build_texts(document, _unique_docname(docs, docname_for(document.document_name)))
        await docs.aadd_texts(texts, doc, settings=settings)
        docnames[document.document_id] = doc.docname
    all_chunks = [c for d in documents for c in d.chunks]
    return ImportSummary(len(documents), len(all_chunks), image_count(all_chunks), replaced, docnames)
