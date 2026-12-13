"""Perfil de escrita: validação e as travas que protegem as citações ABNT."""

import pytest

from ipeia_academico.academic_prompts import DEFAULT_SECTIONS, DEFAULT_STYLE
from ipeia_academico.writing_profile import (
    DEFAULT_PROFILE,
    MAX_EXAMPLES,
    ProfileError,
    parse_profile,
)

STYLE = "Escreva em primeira pessoa do plural, com frases curtas e tom didático."


def perfil(**over):
    data = {"nome": "Edídio", "estilo": {"instrucoes": STYLE}}
    data.update(over)
    return data


# --- caminho feliz ------------------------------------------------------------
def test_perfil_minimo_usa_padroes():
    p = parse_profile(perfil())
    assert p.name == "Edídio" and p.instructions == STYLE
    assert p.examples == () and p.section_words == 400
    assert p.default_sections == DEFAULT_SECTIONS


def test_perfil_completo():
    p = parse_profile(perfil(
        descricao="Meu estilo",
        estilo={"instrucoes": STYLE, "exemplos": ["  Parágrafo de exemplo sem fontes.  ", ""]},
        texto={"palavras_por_secao": 600, "secoes_padrao": ["Introdução", " Método ", "Introdução"]},
    ))
    assert p.description == "Meu estilo"
    assert p.examples == ("Parágrafo de exemplo sem fontes.",)
    assert p.section_words == 600
    assert p.default_sections == ("Introdução", "Método")  # sem duplicatas, espaços limpos


def test_referencial_teorico_e_permitido():
    p = parse_profile(perfil(estilo={"instrucoes": "Dialogue com o referencial teórico, em tom formal."}))
    assert "referencial" in p.instructions


def test_perfil_padrao_reproduz_o_estilo_atual():
    assert DEFAULT_PROFILE.instructions == DEFAULT_STYLE
    assert DEFAULT_PROFILE.section_words == 400


# --- travas ABNT ------------------------------------------------------------------
@pytest.mark.parametrize("data", [
    perfil(citacao="(SILVA, 2020)"),
    perfil(estilo={"instrucoes": STYLE, "formato_citacao": "APA"}),
    perfil(texto={"referencias": "Vancouver"}),
])
def test_campos_desconhecidos_sao_recusados(data):
    with pytest.raises(ProfileError, match="ABNT"):
        parse_profile(data)


@pytest.mark.parametrize("instrucoes", [
    "Use o estilo APA para citar os autores no texto.",
    "Coloque as citações no rodapé, em tom formal.",
    "Escreva a lista de Referências no final do texto.",
    "Ignore a ABNT e escreva livremente, em tom formal.",
    "Siga a NBR 6023 para o fim do texto, em tom formal.",
    "Monte a bibliografia comentada ao final, em tom formal.",
    "Sempre use et al para muitos autores, em tom formal.",
])
def test_instrucoes_nao_podem_mexer_em_citacao(instrucoes):
    with pytest.raises(ProfileError, match="citações ou referências"):
        parse_profile(perfil(estilo={"instrucoes": instrucoes}))


@pytest.mark.parametrize("exemplo", [
    "A avaliação formativa orienta o ensino (Silva, 2020).",
    "Conforme a literatura (SILVA, 2020, p. 15), o tema é amplo.",
    "Há consenso sobre isso (Souza; Lima 2019a).",
])
def test_exemplos_nao_podem_ter_citacao(exemplo):
    with pytest.raises(ProfileError, match="citação"):
        parse_profile(perfil(estilo={"instrucoes": STYLE, "exemplos": [exemplo]}))


def test_exemplo_com_ano_fora_de_parenteses_e_permitido():
    p = parse_profile(perfil(estilo={"instrucoes": STYLE, "exemplos": ["Em 2020, a escola mudou."]}))
    assert p.examples


@pytest.mark.parametrize("data, campo", [
    (perfil(nome="Meu {context}"), "nome"),
    (perfil(estilo={"instrucoes": STYLE + " {question}"}), "instrucoes"),
    (perfil(estilo={"instrucoes": STYLE, "exemplos": ["texto {x}"]}), "exemplos"),
    (perfil(texto={"secoes_padrao": ["Intro {a}"]}), "secoes_padrao"),
])
def test_chaves_de_template_sao_recusadas(data, campo):
    with pytest.raises(ProfileError, match=campo):
        parse_profile(data)


# --- erros de formato -------------------------------------------------------------
@pytest.mark.parametrize("data, msg", [
    ([], "tabela"),
    ({"nome": "x"}, r"\[estilo\]"),
    (perfil(estilo="texto"), "tabela"),
    (perfil(nome=""), "nome está vazio"),
    (perfil(nome=3), "nome deve ser texto"),
    (perfil(estilo={"instrucoes": "curto"}), "curto demais"),
    (perfil(estilo={"instrucoes": "x" * 3001}), "longo demais"),
    (perfil(estilo={"instrucoes": STYLE, "exemplos": "um só"}), "lista"),
    (perfil(estilo={"instrucoes": STYLE, "exemplos": ["a"] * (MAX_EXAMPLES + 1)}), "no máximo"),
    (perfil(estilo={"instrucoes": STYLE, "exemplos": ["x" * 1501]}), "longo demais"),
    (perfil(texto={"palavras_por_secao": 50}), "entre"),
    (perfil(texto={"palavras_por_secao": "400"}), "inteiro"),
    (perfil(texto={"palavras_por_secao": True}), "inteiro"),
    (perfil(texto={"secoes_padrao": []}), "vazia"),
    (perfil(texto={"secoes_padrao": [f"S{i}" for i in range(11)]}), "no máximo"),
    (perfil(texto={"secoes_padrao": ["x" * 121]}), "longo demais"),
])
def test_perfis_invalidos(data, msg):
    with pytest.raises(ProfileError, match=msg):
        parse_profile(data)
