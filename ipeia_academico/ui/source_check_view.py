"""Tela do botão "Conferir fontes" (só exibição; a regra está em source_check_service)."""

from __future__ import annotations

from collections.abc import Callable, Coroutine, Sequence
from typing import Any

import streamlit as st

from ipeia_academico.abnt import page_locator
from ipeia_academico.export import source_report_to_markdown
from ipeia_academico.source_check import Evidence, Verdict
from ipeia_academico.source_check_service import (
    CheckedSentence,
    SourceChecker,
    SourceCheckError,
    SourceReport,
)
from ipeia_academico.ui_helpers import escape_markdown

RunAsync = Callable[[Coroutine[Any, Any, Any]], Any]

_ICONS = {
    Verdict.SUPPORTED: "✅",
    Verdict.PARTIAL: "🟡",
    Verdict.WEAK: "🔴",
    Verdict.MISSING: "⛔",
}
_STATE_KEY = "source_report"


def clear_report() -> None:
    st.session_state[_STATE_KEY] = None


def render_source_check(
    get_checker: Callable[[], SourceChecker],
    result_id: int,
    sessions: Sequence[Any],
    titles: Sequence[str],
    run: RunAsync,
) -> None:
    """`get_checker` só é chamado no clique: carregar o embedding custa memória e tempo."""
    st.markdown("#### Conferir fontes")
    st.caption(
        "Para cada frase com citação, mostra o trecho do documento anexado que a sustenta "
        "(documento e página) e sinaliza as frases cujo trecho não se parece com o que foi escrito. "
        "A nota é um indicador aproximado: leia o trecho antes de decidir."
    )
    if st.button("Conferir fontes", key=f"check_sources_{result_id}"):
        with st.spinner("Comparando cada frase com os trechos citados…"):
            try:
                report = run(get_checker().check(sessions, titles))
            except SourceCheckError as exc:
                st.error(str(exc))
                return
            except Exception as exc:  # noqa: BLE001 (falha ao carregar o modelo de embedding)
                st.error(f"Não foi possível carregar o modelo de embedding: {exc}")
                return
        st.session_state[_STATE_KEY] = (result_id, report)

    stored = st.session_state.get(_STATE_KEY)
    if stored and stored[0] == result_id:
        _render_report(stored[1])


def _render_report(report: SourceReport) -> None:
    if not report.sentences:
        st.info("Nenhuma frase com citação foi encontrada neste resultado.")
        return
    summary = " · ".join(
        f"{_ICONS[v]} {v.value}: {report.count(v)}" for v in Verdict if report.count(v)
    )
    st.markdown(f"**{len(report.sentences)} frase(s) com citação** · {summary}")
    only_review = st.checkbox("Mostrar só as que precisam de revisão", value=bool(report.needs_review))
    items = report.needs_review if only_review else report.sentences
    if only_review and not items:
        st.success("Todas as frases citadas têm um trecho parecido no documento.")
    section = None
    for item in items:
        if item.check.sentence.section and item.check.sentence.section != section:
            section = item.check.sentence.section
            st.markdown(f"**Seção: {escape_markdown(section)}**")
        _render_sentence(item)
    st.download_button(
        "Baixar conferência (.md)",
        data=source_report_to_markdown(report),
        file_name="conferencia-de-fontes-ipeia-academico.md",
        mime="text/markdown",
    )


def _render_sentence(item: CheckedSentence) -> None:
    check = item.check
    score = check.best_score
    label = f"{_ICONS[check.verdict]} **{check.verdict.value}**"
    if score is not None:
        label += f" (semelhança {score:.0%})"
    with st.container(border=True):
        st.markdown(label)
        st.markdown(f"**No texto:** {item.display}")
        for evidence in check.evidences:
            _render_evidence(evidence)


def _render_evidence(evidence: Evidence) -> None:
    if evidence.score is None:
        st.warning(
            f"A citação `{evidence.key}` não corresponde a nenhum trecho lido: a IA inventou a "
            "marca e ela foi retirada do texto. Confira esta frase."
        )
        return
    where = escape_markdown(evidence.docname)
    locator = page_locator(evidence.pages)
    where += f", {locator}" if locator else " (sem número de página)"
    if evidence.source_file:
        where += f" · arquivo `{evidence.source_file}`"
    st.caption(f"No documento: {where}")
    st.markdown("> " + escape_markdown(evidence.passage))
