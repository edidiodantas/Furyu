"""Aba "Buscar artigos": busca em acesso aberto e botões do Portal CAPES."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import date
from typing import Any

import streamlit as st

from ipeia_academico.abnt import BibReferenceError, prefill_from_catalog
from ipeia_academico.config import AppConfig
from ipeia_academico.library import LibraryError, sha256_bytes
from ipeia_academico.research_service import ResearchService
from ipeia_academico.search import (
    SearchError,
    download_pdf,
    resolve_pdf_url,
    safe_pdf_filename,
    search_academic,
)
from ipeia_academico.search.capes import capes_search_url, capes_title_url
from ipeia_academico.ui.library_view import index_file
from ipeia_academico.ui_helpers import escape_markdown, hit_button_key, hit_details

RunAsync = Callable[[Coroutine[Any, Any, Any]], Any]

_CAPES_HELP = (
    "Abre no seu navegador. Entre pelo Acesso CAFe com a conta da sua instituição. "
    "O programa não acessa nem baixa nada do portal."
)


def init_state() -> None:
    st.session_state.setdefault("search_hits", [])
    st.session_state.setdefault("search_note", "")


def clear_results() -> None:
    st.session_state.search_hits = []
    st.session_state.search_note = ""


def render_search(config: AppConfig, service: ResearchService, run: RunAsync, llm_ok: bool) -> None:
    st.caption("Só fontes legais de acesso aberto, sem login. Fontes e e-mail em Configurações.")
    # Formulário: Enter no campo já busca, sem precisar clicar.
    with st.form("search_form", border=False):
        query_col, button_col = st.columns([5, 1], vertical_alignment="bottom")
        with query_col:
            query = st.text_input("Tema ou título", placeholder="Ex.: educação inclusiva Brasil")
        with button_col:
            clicked = st.form_submit_button("Buscar", type="primary", use_container_width=True)
    if clicked:
        _run_search(config, query)

    capes_url = capes_search_url(query)
    if capes_url:
        st.link_button("Abrir esta busca no Portal de Periódicos CAPES", capes_url, help=_CAPES_HELP,
                       icon=":material/open_in_new:")
    hits = st.session_state.search_hits
    if hits:
        n_open = sum(1 for h in hits if h.has_open_pdf)
        st.write(f"{len(hits)} resultado(s) via {st.session_state.search_note} · {n_open} com PDF aberto:")
        for i, hit in enumerate(hits):
            _render_hit(config, service, run, llm_ok, i, hit)


def _run_search(config: AppConfig, query: str) -> None:
    if not query.strip():
        st.warning("Digite um tema para buscar.")
        return
    with st.spinner("Consultando catálogos…"):
        try:
            hits, note = search_academic(
                query,
                s2_key=config.semantic_scholar_key,
                email=config.contact_email,
                openalex_key=config.openalex_api_key,
                core_key=config.core_api_key,
                sources=config.search_sources,
            )
            st.session_state.search_hits, st.session_state.search_note = hits, note
        except SearchError as exc:
            clear_results()
            st.error(str(exc))
    if not st.session_state.search_hits:
        st.info("Nenhum artigo encontrado. Tente outras palavras.")


def _render_hit(
    config: AppConfig, service: ResearchService, run: RunAsync, llm_ok: bool, i: int, hit
) -> None:
    with st.container(border=True):
        st.markdown(f"**{escape_markdown(hit.title)}** ({hit.year or '?'})")
        details = hit_details(hit)
        if details:
            st.caption(escape_markdown(details))
        if hit.abstract:
            with st.expander("Resumo do artigo"):
                st.write(hit.abstract)
        key = hit_button_key(i, hit)
        download_col, capes_col = st.columns(2)
        with download_col:
            download = st.button(
                "Baixar PDF aberto e indexar" if hit.has_open_pdf else "Sem PDF aberto",
                key=key,
                disabled=not (llm_ok and hit.has_open_pdf),
                use_container_width=True,
                help=None if hit.has_open_pdf else
                "Baixe no site da revista ou pelo Portal CAPES e envie em Meus documentos.",
            )
        with capes_col:
            title_url = capes_title_url(hit.title)
            if title_url:
                st.link_button("Procurar no Portal CAPES", title_url, key=f"capes-{key}",
                               help=_CAPES_HELP, use_container_width=True)
        if download:
            _download_and_index(config, service, run, hit)


def _download_and_index(config: AppConfig, service: ResearchService, run: RunAsync, hit) -> None:
    with st.status("Obtendo PDF…", expanded=True) as status:
        try:
            url = resolve_pdf_url(hit, config.contact_email)
            if not url:
                raise RuntimeError("Sem PDF em acesso aberto. Baixe no site da revista.")
            path = download_pdf(url, config.pdf_dir, safe_pdf_filename(hit.title, hit.year))
            digest = sha256_bytes(path.read_bytes())
            if service.is_indexed(digest):
                path.unlink(missing_ok=True)  # mesmo conteúdo já está no acervo
                status.update(label="Este PDF já está no acervo", state="complete")
                return
            st.write("Indexando (pode demorar)…")
            index_file(service, run, path, digest, source=f"download:{url}")
            _prefill_reference(service, digest, hit, url)
            status.update(label=f"Indexado: {path.name}", state="complete")
        except Exception as exc:  # noqa: BLE001
            status.update(label="Não foi possível indexar", state="error")
            st.error(str(exc))


def _prefill_reference(service: ResearchService, digest: str, hit, url: str) -> None:
    """Aproveita os dados do catálogo como referência inicial (você pode corrigir)."""
    data = prefill_from_catalog(
        title=hit.title, year=hit.year, authors=hit.authors, venue=hit.venue, doi=hit.doi, url=url,
        names_are_given_first=hit.source.startswith(("semantic-scholar", "crossref", "openalex", "arxiv")),
        today=date.today(),
    )
    try:
        service.set_reference(digest, data)
        st.caption("Dados da referência preenchidos pelo catálogo. Confira em *Dados da referência (ABNT)*.")
    except (BibReferenceError, LibraryError):
        st.caption("Preencha os dados da referência em *Dados da referência (ABNT)*.")
