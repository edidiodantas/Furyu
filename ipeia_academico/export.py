"""Exporta a resposta para Markdown, para reaproveitar na escrita de textos."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ipeia_academico.abnt import page_locator
from ipeia_academico.source_check_service import SourceReport


def extract_answer_text(session: Any) -> str:
    """Texto da resposta, tolerando variações de versão do PQASession."""
    for attr in ("formatted_answer", "answer"):
        value = getattr(session, attr, None)
        if isinstance(value, str) and value.strip():
            return value
    return str(session)


def extract_references(session: Any) -> str:
    value = getattr(session, "references", None)
    return value.strip() if isinstance(value, str) else ""


def answer_to_markdown(
    question: str, answer: str, references: str, *, model: str, generated_at: datetime
) -> str:
    """Monta um .md com pergunta, resposta e referências."""
    parts = [
        "# Resposta do IPeia Acadêmico",
        "",
        f"- **Data:** {generated_at.strftime('%Y-%m-%d %H:%M')}",
        f"- **Modelo:** {model}",
        "",
        "## Pergunta",
        "",
        question.strip(),
        "",
        "## Resposta",
        "",
        answer.strip(),
        "",
    ]
    if references and references not in answer:
        parts += ["## Referências", "", references, ""]
    parts += [
        "---",
        "_Gerado por IA local a partir do seu acervo. Confira cada citação no "
        "documento original antes de usar em um trabalho acadêmico._",
        "",
    ]
    return "\n".join(parts)


def document_to_markdown(
    title: str,
    request: str,
    body: str,
    references: tuple[str, ...] | list[str],
    *,
    model: str,
    generated_at: datetime,
    missing_docnames: tuple[str, ...] | list[str] = (),
) -> str:
    """Resposta, resumo ou texto acadêmico em .md, com REFERÊNCIAS ao final."""
    parts = [
        f"# {title.strip()}",
        "",
        f"- **Data:** {generated_at.strftime('%Y-%m-%d %H:%M')}",
        f"- **Modelo:** {model}",
        f"- **Pedido:** {' '.join(request.split())}",
        "",
        body.strip(),
        "",
    ]
    if references:
        parts += ["## REFERÊNCIAS", "", *[f"{ref}\n" for ref in references]]
    if missing_docnames:
        parts += [
            "> Sem dados ABNT preenchidos: " + ", ".join(missing_docnames)
            + ". Complete-os em *Dados da referência (ABNT)*.",
            "",
        ]
    parts += [
        "---",
        "_Gerado por IA a partir do seu acervo. Confira cada citação e página no "
        "documento original antes de usar em um trabalho acadêmico._",
        "",
    ]
    return "\n".join(parts)


def source_report_to_markdown(report: SourceReport) -> str:
    """Conferência de fontes em Markdown: frase, veredito, documento, página e trecho."""
    lines = [
        "# Conferência de fontes",
        "",
        "> A semelhança é um indicador aproximado. Leia o trecho antes de decidir.",
        "",
    ]
    section = None
    for i, item in enumerate(report.sentences, start=1):
        check = item.check
        if check.sentence.section and check.sentence.section != section:
            section = check.sentence.section
            lines += [f"## {section}", ""]
        score = check.best_score
        verdict = check.verdict.value + (f" (semelhança {score:.0%})" if score is not None else "")
        lines += [f"### Frase {i}: {verdict}", "", item.display, ""]
        for ev in check.evidences:
            if ev.score is None:
                lines += [f"- Citação `{ev.key}` sem trecho correspondente (inventada pela IA).", ""]
                continue
            where = ev.docname + (f", {page_locator(ev.pages)}" if ev.pages else " (sem página)")
            lines += [f"- {where}", "", "> " + ev.passage, ""]
    return "\n".join(lines).rstrip() + "\n"
