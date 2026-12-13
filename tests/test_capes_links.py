"""Links para o Portal de Periódicos CAPES: só monta URL, nunca acessa a rede."""

from urllib.parse import parse_qs, urlsplit

import pytest

from ipeia_academico.search.capes import (
    CAPES_SEARCH,
    MAX_QUERY_CHARS,
    capes_search_url,
    capes_title_url,
)


def query_of(url: str) -> str:
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == CAPES_SEARCH
    return parse_qs(parts.query)["q"][0]


def test_busca_simples_no_formato_do_portal():
    url = capes_search_url("formacao inicial")
    assert url == f"{CAPES_SEARCH}?q=formacao+inicial"


def test_busca_codifica_acentos_e_simbolos():
    url = capes_search_url("educação & inclusão #2")
    assert "&" not in url.split("?q=", 1)[1]  # o & do texto não vira outro parâmetro
    assert "#" not in url
    assert query_of(url) == "educação & inclusão #2"


def test_busca_normaliza_espacos():
    assert query_of(capes_search_url("  educação \n  inclusiva  ")) == "educação inclusiva"


@pytest.mark.parametrize("vazio", ["", "   ", "\n\t", None])
def test_busca_vazia_nao_gera_link(vazio):
    assert capes_search_url(vazio) == ""


def test_busca_longa_e_cortada():
    assert len(query_of(capes_search_url("a" * 1000))) == MAX_QUERY_CHARS


def test_titulo_vai_entre_aspas():
    assert query_of(capes_title_url("Educação inclusiva no Brasil")) == '"Educação inclusiva no Brasil"'


def test_titulo_com_aspas_internas_nao_quebra_a_frase():
    assert query_of(capes_title_url('O "novo" ensino médio')) == '"O novo ensino médio"'


def test_titulo_longo_mantem_aspas_de_fechamento():
    q = query_of(capes_title_url("palavra " * 100))
    assert q.startswith('"') and q.endswith('"') and len(q) <= MAX_QUERY_CHARS


@pytest.mark.parametrize("titulo", ["", "  ", "Sem título", None])
def test_titulo_vazio_ou_placeholder_nao_gera_link(titulo):
    assert capes_title_url(titulo) == ""
