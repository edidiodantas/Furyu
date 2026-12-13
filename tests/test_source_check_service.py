"""Conferir fontes: serviço com embedding falso e as citações ABNT intactas."""

import asyncio
import re
from types import SimpleNamespace as NS

import pytest

from ipeia_academico.export import source_report_to_markdown
from ipeia_academico.source_check import Verdict
from ipeia_academico.source_check_service import SourceChecker, SourceCheckError

K1, K2, KX = "pqac-aaaaaaaa", "pqac-bbbbbbbb", "pqac-zzzzzzzz"
TRECHO_1 = (
    "A avaliação formativa acompanha a aprendizagem durante o processo. "
    "Ela orienta o professor a ajustar o ensino."
)
TRECHO_2 = "Os gatos dormem muitas horas por dia em lugares quentes da casa."


async def bag_of_words(texts):
    """Embedding falso: contagem de palavras num vocabulário comum (determinístico)."""
    words = [re.findall(r"\w+", t.lower()) for t in texts]
    vocab = sorted({w for ws in words for w in ws})
    return [[float(ws.count(v)) for v in vocab] for ws in words]


def session(raw, *contexts):
    return NS(raw_answer=raw, contexts=list(contexts))


def ctx(key, docname, name, text):
    return NS(id=key, text=NS(name=name, text=text, doc=NS(docname=docname)))


def checker(embed=bag_of_words):
    return SourceChecker(embed, lambda raw, s: raw.replace(f"({K1})", "(Silva, 2020, p. 3)"))


def test_localiza_trecho_e_pagina_e_sinaliza_frase_fraca():
    s = session(
        f"A avaliação formativa acompanha a aprendizagem durante o processo ({K1}). "
        f"O professor usa gatos para dormir ({K2}).",
        ctx(K1, "Silva2020", "Silva2020 pages 3", TRECHO_1),
        ctx(K2, "Lima2019", "Lima2019 pages 7-8", TRECHO_2),
    )
    report = asyncio.run(checker().check([s], ["Introdução"]))

    first, second = report.sentences
    assert first.check.verdict is Verdict.SUPPORTED
    ev = first.check.evidences[0]
    assert (ev.docname, ev.pages) == ("Silva2020", "3")
    assert ev.passage.startswith("A avaliação formativa acompanha")
    assert first.display.endswith("(Silva, 2020, p. 3).")  # frase como no texto final (ABNT)
    assert first.check.sentence.section == "Introdução"

    assert second.check.verdict is Verdict.WEAK
    assert second.check.evidences[0].pages == "7-8"
    assert report.needs_review == (second,)


def test_chave_inventada_vira_fonte_inexistente():
    s = session(f"Frase qualquer sobre avaliação ({KX}).", ctx(K1, "Silva2020", "x pages 1", TRECHO_1))
    report = asyncio.run(checker().check([s]))
    assert report.sentences[0].check.verdict is Verdict.MISSING
    assert report.count(Verdict.MISSING) == 1


def test_sem_frases_citadas_nao_chama_o_embedding():
    async def falha(texts):
        raise AssertionError("não deveria ser chamado")

    report = asyncio.run(checker(falha).check([session("Texto sem citação.")]))
    assert report.sentences == ()


def test_erro_do_embedding_vira_source_check_error():
    async def falha(texts):
        raise RuntimeError("modelo não carregou")

    s = session(f"Frase ({K1}).", ctx(K1, "D", "D pages 1", TRECHO_1))
    with pytest.raises(SourceCheckError, match="modelo não carregou"):
        asyncio.run(checker(falha).check([s]))


def test_quantidade_errada_de_vetores():
    async def curto(texts):
        return [[1.0]]

    s = session(f"Frase ({K1}).", ctx(K1, "D", "D pages 1", TRECHO_1))
    with pytest.raises(SourceCheckError, match="quantidade"):
        asyncio.run(checker(curto).check([s]))


def test_nao_altera_o_texto_nem_a_sessao():
    raw = f"A avaliação formativa acompanha a aprendizagem ({K1})."
    s = session(raw, ctx(K1, "Silva2020", "Silva2020 pages 3", TRECHO_1))
    asyncio.run(checker().check([s]))
    assert s.raw_answer == raw and len(s.contexts) == 1


def test_markdown_da_conferencia():
    s = session(
        f"A avaliação formativa acompanha a aprendizagem durante o processo ({K1}). Inventada ({KX}).",
        ctx(K1, "Silva2020", "Silva2020 pages 3", TRECHO_1),
    )
    md = source_report_to_markdown(asyncio.run(checker().check([s], ["Introdução"])))
    assert md.startswith("# Conferência de fontes")
    assert "## Introdução" in md and "Silva2020, p. 3" in md
    assert "> A avaliação formativa acompanha" in md
    assert "sem trecho correspondente" in md
