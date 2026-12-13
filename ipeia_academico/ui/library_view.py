"""Aba "Meus documentos": enviar arquivos, ver o acervo e os dados ABNT."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import streamlit as st

from ipeia_academico.library import ALLOWED_EXTENSIONS, InvalidDocumentError, LibraryError, sha256_bytes
from ipeia_academico.research_service import IndexOutcome, ResearchService
from ipeia_academico.ui.reference_form import render_reference_form
from ipeia_academico.ui_helpers import escape_markdown

RunAsync = Callable[[Coroutine[Any, Any, Any]], Any]


def index_file(service: ResearchService, run: RunAsync, path: Path, digest: str, source: str) -> None:
    result = run(service.add_document(path, digest, source=source))
    if result.outcome is IndexOutcome.ALREADY_INDEXED:
        st.info(f"Já estava no acervo: {result.filename}")
    else:
        st.success(f"Indexado: {result.docname or result.filename}")


def render_library(service: ResearchService, run: RunAsync, llm_ok: bool) -> None:
    exts = [e.lstrip(".") for e in ALLOWED_EXTENSIONS]
    uploaded = st.file_uploader(
        "Envie artigos e livros",
        type=exts,
        accept_multiple_files=True,
        help="Os arquivos ficam no seu computador e o índice é salvo em disco.",
        disabled=not llm_ok,
    )
    for f in uploaded or []:
        _process_upload(service, run, f)
    _render_document_list(service)
    render_reference_form(service)


def _process_upload(service: ResearchService, run: RunAsync, f) -> None:
    data = f.getvalue()
    digest = sha256_bytes(data)
    if digest in st.session_state.failed_uploads or service.is_indexed(digest):
        return  # Streamlit reenvia a lista a cada rerun; só processa o que é novo
    with st.status(f"Processando `{f.name}`… (pode demorar)", expanded=True) as status:
        try:
            stored = service.store_file(f.name, data)
            st.write("Extraindo texto, gerando embeddings e metadados…")
            index_file(service, run, stored.path, stored.sha256, source="upload")
            status.update(label=f"Pronto: {f.name}", state="complete")
        except (InvalidDocumentError, LibraryError) as exc:
            st.session_state.failed_uploads.add(digest)
            status.update(label=f"Rejeitado: {f.name}", state="error")
            st.error(str(exc))
        except Exception as exc:  # noqa: BLE001 (erros do PaperQA/LiteLLM são variados)
            st.session_state.failed_uploads.add(digest)
            status.update(label=f"Erro ao indexar {f.name}", state="error")
            st.error(f"Falha: {exc}")


def _render_document_list(service: ResearchService) -> None:
    docs = service.list_documents()
    with st.expander(f"Documentos no acervo ({len(docs)})", expanded=False):
        if not docs:
            st.caption("Nenhum documento ainda.")
        for entry in docs:
            st.markdown(f"- **{escape_markdown(entry.docname)}**  \n  `{entry.filename}`")
