"""Conferir fontes: funções puras (frases, passagens, semelhança e veredito)."""

from types import SimpleNamespace as NS

import pytest

from ipeia_academico.source_check import (
    CitedSentence,
    Evidence,
    Thresholds,
    Verdict,
    best_passage,
    build_check,
    chunks_from_contexts,
    cited_sentences,
    classify,
    cosine,
    split_passages,
    split_sentences,
    strip_keys,
    texts_to_embed,
)

K1, K2, KX = "pqac-aaaaaaaa", "pqac-bbbbbbbb", "pqac-zzzzzzzz"


def ctx(key, docname, name, text, **extra):
    return NS(id=key, text=NS(name=name, text=text, doc=NS(docname=docname), **extra))


def test_split_sentences_respeita_paragrafos_e_chaves():
    raw = f"Primeira frase ({K1}). Segunda frase ({K1}, {K2}).\n\nTerceira sem fonte."
    assert split_sentences(raw) == [
        f"Primeira frase ({K1}).",
        f"Segunda frase ({K1}, {K2}).",
        "Terceira sem fonte.",
    ]


def test_strip_keys():
    assert strip_keys(f"A escola muda ({K1}, {K2}).") == "A escola muda."
    assert strip_keys(f"Solta {K1} aqui.") == "Solta aqui."


def test_cited_sentences_so_frases_com_chave_e_sem_repetir_chave():
    raw = f"Sem fonte. Com fonte ({K1}; {K1}). Outra ({K2})."
    found = cited_sentences(raw, "Introdução")
    assert [s.keys for s in found] == [(K1,), (K2,)]
    assert found[0] == CitedSentence("Introdução", f"Com fonte ({K1}; {K1}).", "Com fonte.", (K1,))


def test_split_passages_junta_frases_curtas():
    text = "Curta. " + "Uma frase longa o bastante para ser passagem sozinha. Fim."
    passages = split_passages(text)
    assert len(passages) == 1 and passages[0].startswith("Curta. Uma frase longa")
    assert split_passages("") == ()


def test_chunks_from_contexts_le_pagina_e_arquivo():
    chunks = chunks_from_contexts([
        ctx(K1, "Silva2020", "Silva2020 pages 3-4", "Texto do PDF com conteúdo suficiente aqui."),
        ctx(K2, "Notas", "Notas chunk 1", "Arquivo de texto sem página nenhuma aqui.",
            source_file="/a/x.pdf"),
        NS(id="", text=None),  # incompleto: ignorado
    ])
    assert chunks[K1].pages == "3-4" and chunks[K1].docname == "Silva2020"
    assert chunks[K2].pages == "" and chunks[K2].source_file == "/a/x.pdf"
    assert set(chunks) == {K1, K2}


def test_cosine():
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine([0, 0], [1, 1]) == 0.0


def test_best_passage_escolhe_a_mais_parecida():
    vectors = {"a": [1, 0], "b": [0.6, 0.8]}
    assert best_passage([0, 1], ["a", "b"], vectors) == ("b", pytest.approx(0.8))


@pytest.mark.parametrize("scores, verdict", [
    ([0.9], Verdict.SUPPORTED),
    ([0.3, 0.71], Verdict.SUPPORTED),  # vale o melhor trecho
    ([0.6], Verdict.PARTIAL),
    ([0.2], Verdict.WEAK),
    ([0.9, None], Verdict.MISSING),  # chave inventada sempre pede revisão
])
def test_classify(scores, verdict):
    evidences = [Evidence("k", "d", "", "p", s) for s in scores]
    assert classify(evidences, Thresholds(0.7, 0.55)) is verdict


def test_thresholds_invalidos():
    with pytest.raises(ValueError):
        Thresholds(0.5, 0.6)


def test_build_check_com_chave_inventada():
    sentence = CitedSentence("", "X.", "X.", (K1, KX))
    chunks = chunks_from_contexts([ctx(K1, "D", "D pages 2", "Passagem longa o bastante para contar aqui.")])
    vectors = {"X.": [1, 0], "Passagem longa o bastante para contar aqui.": [1, 0]}
    check = build_check(sentence, chunks, vectors, Thresholds())
    assert check.verdict is Verdict.MISSING
    assert check.evidences[0].pages == "2" and check.evidences[0].score == pytest.approx(1.0)
    assert check.evidences[1].score is None
    assert check.best_score == pytest.approx(1.0)


def test_texts_to_embed_sem_repetir():
    chunks = chunks_from_contexts([ctx(K1, "D", "D", "Passagem longa o bastante para contar aqui.")])
    sentences = [CitedSentence("", "A", "A.", (K1,)), CitedSentence("", "B", "B.", (K1, KX))]
    assert texts_to_embed(sentences, chunks) == ["A.", "Passagem longa o bastante para contar aqui.", "B."]
