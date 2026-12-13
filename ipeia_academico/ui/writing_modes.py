"""Seção "Pergunta / Resumo / Texto acadêmico" e exibição do resultado."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import streamlit as st

from ipeia_academico.academic_prompts import Mode, WritingInputError
from ipeia_academico.chunk_media import ChunkImages, cited_images, images_of_text
from ipeia_academico.citations import FormattedAnswer
from ipeia_academico.config import AppConfig
from ipeia_academico.export import document_to_markdown
from ipeia_academico.research_service import QuestionError, ResearchService
from ipeia_academico.source_check_service import SourceChecker
from ipeia_academico.ui.source_check_view import clear_report, render_source_check
from ipeia_academico.ui_helpers import escape_markdown, format_score
from ipeia_academico.writing_service import AcademicWriter

RunAsync = Callable[[Coroutine[Any, Any, Any]], Any]

_MODE_LABELS = {
    Mode.QUESTION: "Pergunta",
    Mode.SUMMARY: "Resumo de documento",
    Mode.ACADEMIC_TEXT: "Texto acadêmico",
}
_TITLES = {
    Mode.QUESTION: "Resposta do IPeia Acadêmico",
    Mode.SUMMARY: "Resumo",
    Mode.ACADEMIC_TEXT: "Texto acadêmico",
}


@dataclass(frozen=True)
class ShownResult:
    mode: Mode
    request: str
    formatted: FormattedAnswer
    sessions: tuple[Any, ...]
    section_titles: tuple[str, ...] = ()  # uma por sessão, no Texto acadêmico


def init_state() -> None:
    st.session_state.setdefault("last_result", None)


def clear_result() -> None:
    st.session_state.last_result = None
    clear_report()


def render_modes(
    config: AppConfig,
    service: ResearchService,
    writer: AcademicWriter,
    llm_ok: bool,
    run: RunAsync,
) -> None:
    mode = st.segmented_control(
        "O que você quer?", options=list(Mode), format_func=_MODE_LABELS.get,
        default=Mode.QUESTION, required=True, key="writing_mode", label_visibility="collapsed",
    )
    has_docs = service.has_documents()
    if not has_docs:
        st.info("O acervo está vazio. Envie arquivos em **Meus documentos** ou baixe em **Buscar artigos**.")
    if mode is Mode.QUESTION:
        _question(config, service, llm_ok and has_docs, run)
    elif mode is Mode.SUMMARY:
        _summary(config, service, writer, llm_ok and has_docs, run)
    else:
        _academic_text(config, writer, llm_ok and has_docs, run)


def _question(config: AppConfig, service: ResearchService, enabled: bool, run: RunAsync) -> None:
    question = st.text_input(
        "Pergunte sobre o seu acervo",
        placeholder="Ex.: Quais são as principais conclusões sobre avaliação formativa?",
    )
    if st.button("Perguntar", type="primary", disabled=not (enabled and question.strip())):
        _execute(config, Mode.QUESTION, question, lambda: service.ask(question, config.answer_language), run)


def _summary(
    config: AppConfig, service: ResearchService, writer: AcademicWriter, enabled: bool, run: RunAsync
) -> None:
    names = [e.docname for _, e in service.list_entries()]
    docname = st.selectbox(
        "Documento a resumir", options=names, disabled=not names,
        help="O resumo usa só trechos deste documento: objetivo, método, resultados e conclusões.",
    )
    if st.button("Resumir", type="primary", disabled=not (enabled and docname)):
        _execute(
            config, Mode.SUMMARY, f"Resumo de {docname}",
            lambda: writer.summarize_document(docname, config.answer_language), run,
        )


def _academic_text(config: AppConfig, writer: AcademicWriter, enabled: bool, run: RunAsync) -> None:
    theme = st.text_area(
        "Tema e objetivo do texto",
        placeholder="Ex.: Avaliação formativa no ensino fundamental: conceitos e desafios.",
    )
    profile = writer.profile
    with st.expander(f"Seções do texto ({len(profile.default_sections)})"):
        sections = st.text_area(
            "Seções (uma por linha)", value="\n".join(profile.default_sections), height=110,
            help="Cada seção é escrita com uma busca própria no acervo e leva o tempo de uma "
            "pergunta. Mais seções = mais tempo.",
        )
    st.caption(f"Estilo: {escape_markdown(profile.name)} · citações em ABNT. Detalhes em Configurações.")
    if st.button("Escrever texto", type="primary", disabled=not (enabled and theme.strip())):
        _write_sections(config, writer, theme, sections, run)


def _write_sections(
    config: AppConfig, writer: AcademicWriter, theme: str, sections_raw: str, run: RunAsync
) -> None:
    """Uma chamada por seção, para mostrar o progresso na tela.

    O progresso é escrito aqui, na thread do Streamlit: a IA roda em outra
    thread (BackgroundLoop), onde `st.write` não funciona.
    """
    try:
        theme, sections = writer.plan_text(theme, sections_raw)
    except WritingInputError as exc:
        st.warning(str(exc))
        return
    with st.status(f"Escrevendo {len(sections)} seções com `{config.llm_model}`…", expanded=True) as status:
        written = []
        try:
            for i, title in enumerate(sections, start=1):
                st.write(f"Seção {i} de {len(sections)}: {title}…")
                written.append(run(writer.write_section(theme, title, sections, config.answer_language)))
        except Exception as exc:  # noqa: BLE001 (erros do PaperQA/LiteLLM são variados)
            status.update(label="Erro ao escrever o texto", state="error")
            st.error(f"Falha na seção {len(written) + 1}: {exc}")
            if not written:
                return
            st.info("As seções já escritas foram mantidas abaixo.")
        text = writer.assemble(theme, written)
        st.session_state.last_result = ShownResult(
            Mode.ACADEMIC_TEXT, theme, text.combined, tuple(w.result.session for w in text.sections),
            tuple(w.title for w in text.sections),
        )
        if len(written) == len(sections):
            status.update(label="Texto pronto", state="complete")


def _execute(config: AppConfig, mode: Mode, request: str, make_coro, run: RunAsync) -> None:
    with st.status(f"Processando com `{config.llm_model}`…", expanded=True) as status:
        try:
            outcome = run(make_coro())
        except (QuestionError, WritingInputError) as exc:
            status.update(label="Pedido inválido", state="error")
            st.warning(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 (erros do PaperQA/LiteLLM são variados)
            clear_result()
            status.update(label="Erro na consulta", state="error")
            st.error(f"Falha: {exc}")
            return
        st.session_state.last_result = ShownResult(mode, request, outcome.formatted, (outcome.session,))
        status.update(label="Pronto", state="complete")


def render_result(config: AppConfig, get_checker: Callable[[], SourceChecker], run: RunAsync) -> None:
    shown: ShownResult | None = st.session_state.get("last_result")
    if shown is None:
        return
    title_col, clear_col = st.columns([4, 1], vertical_alignment="center")
    with title_col:
        st.subheader("Resultado")
    with clear_col:
        if st.button("Limpar", icon=":material/close:", use_container_width=True, key="clear_result"):
            clear_result()
            st.rerun()
    formatted = shown.formatted
    st.markdown(formatted.text)
    _render_cited_images(cited_images(shown.sessions))
    if formatted.references:
        st.markdown("#### REFERÊNCIAS")
        for ref in formatted.references:
            st.markdown(ref)
    if formatted.missing_docnames:
        st.warning(
            "Sem dados ABNT: " + ", ".join(formatted.missing_docnames)
            + ". Preencha em *Dados da referência (ABNT)* e gere de novo."
        )
    st.download_button(
        "Baixar (.md)",
        data=document_to_markdown(
            _TITLES[shown.mode], shown.request, formatted.text, formatted.references,
            model=config.llm_name, generated_at=datetime.now(),
            missing_docnames=formatted.missing_docnames,
        ),
        file_name=f"{shown.mode.value}-ipeia-academico.md",
        mime="text/markdown",
    )
    render_source_check(get_checker, id(shown), shown.sessions, shown.section_titles, run)
    with st.expander("Mostrar fontes (trechos usados)", expanded=False):
        _render_contexts(shown.sessions)


def _render_contexts(sessions: tuple[Any, ...]) -> None:
    contexts = [c for s in sessions for c in (getattr(s, "contexts", None) or [])]
    if not contexts:
        st.markdown("Nenhum trecho retornado.")
    for i, ctx in enumerate(contexts, start=1):
        text = getattr(ctx, "text", None)
        score = format_score(getattr(ctx, "score", None))
        st.markdown(f"**Trecho {i}**" + (f" (relevância: {score})" if score else ""))
        name = getattr(text, "name", "")
        if name:
            st.caption(name)
        st.write(getattr(ctx, "context", "") or getattr(text, "text", ""))
        if text is not None:
            _render_images(images_of_text(text))
        st.divider()


def _render_cited_images(groups: list[ChunkImages]) -> None:
    """Padrão IPEIA (PAD-03): figuras, tabelas e fórmulas dos trechos citados."""
    if not groups:
        return
    st.markdown("#### Imagens dos trechos citados")
    for group in groups:
        st.caption(group.title)
        _render_images(group)


def _render_images(group: ChunkImages) -> None:
    if group.images:
        st.image(
            [str(i.path) for i in group.images],
            caption=[f"{i.kind}: {i.path.name}" for i in group.images],
            width=420,
        )
    if group.missing:
        st.warning(
            f"{len(group.missing)} imagem(ns) deste trecho não foram encontradas no disco "
            f"(ex.: {group.missing[0]}). O pacote do Indexador foi movido ou apagado?"
        )
