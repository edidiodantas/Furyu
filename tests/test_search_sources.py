"""Novas fontes (OpenAlex, CORE, arXiv), mescla em paralelo e PDF da SciELO por coleção.

Tudo com httpx.MockTransport: nenhum teste usa a rede real.
"""

from pathlib import Path

import httpx
import pytest

from ipeia_academico.config import ConfigError, load_config
from ipeia_academico.search import PaperHit, SearchError, UnknownSourceError, parsing, search_academic
from ipeia_academico.search.arxiv import _Throttle, arxiv_search_query, parse_arxiv_feed, search_arxiv
from ipeia_academico.search.core_ac import parse_core_work, search_core
from ipeia_academico.search.merge import interleave, merge_hits
from ipeia_academico.search.openalex import openalex_abstract, parse_openalex_work, search_openalex
from ipeia_academico.search.service import resolve_pdf_url, scielo_fallback_url
from ipeia_academico.search.sources import DEFAULT_SOURCES, normalize_sources


def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def hit(**kw):
    base = dict(paper_id="p", title="T", year=2020, authors="", venue="", doi="",
                abstract="", pdf_url="", source="crossref")
    base.update(kw)
    return PaperHit(**base)


OPENALEX_WORK = {
    "id": "https://openalex.org/W1",
    "doi": "https://doi.org/10.1590/abc",
    "display_name": "Educação inclusiva no Brasil",
    "publication_year": 2021,
    "authorships": [{"author": {"display_name": "Ana Silva"}}, {"author": {"display_name": "João Souza"}}],
    "primary_location": {"source": {"display_name": "Revista X"},
                         "landing_page_url": "https://www.scielo.br/j/x/a/1"},
    "best_oa_location": {"pdf_url": "https://www.scielo.br/j/x/a/1/?format=pdf",
                         "landing_page_url": "https://www.scielo.br/j/x/a/1"},
    "open_access": {"is_oa": True, "oa_url": "https://www.scielo.br/j/x/a/1"},
    "abstract_inverted_index": {"inclusiva": [1], "Educação": [0], "importa": [2]},
}

ARXIV_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2101.00001v1</id>
    <published>2021-01-01T00:00:00Z</published>
    <title>Deep   learning
      for education</title>
    <summary>Resumo do preprint.</summary>
    <author><name>Ana Silva</name></author>
    <author><name>Bob Lee</name></author>
    <arxiv:doi>10.1000/xyz</arxiv:doi>
    <link href="http://arxiv.org/abs/2101.00001v1" rel="alternate" type="text/html"/>
    <link title="pdf" href="http://arxiv.org/pdf/2101.00001v1" rel="related" type="application/pdf"/>
  </entry>
</feed>"""


# --- OpenAlex -----------------------------------------------------------------
def test_openalex_remonta_resumo_na_ordem():
    assert openalex_abstract({"b": [1], "a": [0, 2]}) == "a b a"
    assert openalex_abstract(None) == ""


def test_openalex_parse_tira_prefixo_do_doi_e_usa_pdf():
    h = parse_openalex_work(OPENALEX_WORK)
    assert h.doi == "10.1590/abc"
    assert h.pdf_url.endswith("format=pdf")
    assert h.authors == "Ana Silva, João Souza"
    assert h.venue == "Revista X" and h.year == 2021 and h.source == "openalex"
    assert h.abstract == "Educação inclusiva importa"


def test_openalex_sem_pdf_declarado_nao_inventa_link():
    work = {**OPENALEX_WORK, "best_oa_location": {}, "open_access": {"oa_url": "https://x.org/artigo"}}
    assert parse_openalex_work(work).pdf_url == ""


def test_openalex_envia_filtro_aberto_e_chave():
    def handler(request):
        assert request.url.host == "api.openalex.org"
        assert request.url.params["filter"] == "is_oa:true"
        assert request.url.params["api_key"] == "k123"
        return httpx.Response(200, json={"results": [OPENALEX_WORK]})

    with client_for(handler) as c:
        [h] = search_openalex("educação", api_key="k123", client=c)
    assert h.title == "Educação inclusiva no Brasil"


def test_openalex_sem_chave_nao_envia_api_key():
    def handler(request):
        assert "api_key" not in request.url.params
        return httpx.Response(200, json={"results": []})

    with client_for(handler) as c:
        assert search_openalex("x", client=c) == []


def test_openalex_cota_esgotada_explica_o_que_fazer():
    with client_for(lambda r: httpx.Response(429)) as c:
        with pytest.raises(RuntimeError, match="OPENALEX_API_KEY"):
            search_openalex("x", client=c)


def test_openalex_consulta_vazia_nao_chama_rede():
    assert search_openalex("   ") == []


# --- CORE ---------------------------------------------------------------------
def test_core_parse_usa_download_e_ano():
    h = parse_core_work({
        "id": 42, "title": "Repositório", "yearPublished": 2019, "doi": "10.1/core",
        "authors": [{"name": "Silva, Ana"}], "journals": [{"title": "Revista Y"}],
        "downloadUrl": "https://core.ac.uk/download/42.pdf", "abstract": "Resumo",
    })
    assert h.pdf_url == "https://core.ac.uk/download/42.pdf"
    assert h.year == 2019 and h.venue == "Revista Y" and h.paper_id == "core:42"
    assert h.authors == "Silva, Ana"


def test_core_ano_pela_data_quando_falta_year():
    assert parse_core_work({"title": "A", "publishedDate": "2017-03-01T00:00:00"}).year == 2017


def test_core_link_que_nao_e_pdf_fica_de_fora():
    assert parse_core_work({"title": "A", "downloadUrl": "https://repo.br/handle/1"}).pdf_url == ""


def test_core_manda_chave_no_cabecalho_bearer():
    def handler(request):
        assert request.headers["Authorization"] == "Bearer segredo"
        assert request.url.params["q"] == "tema"
        return httpx.Response(200, json={"results": [{"id": 1, "title": "A"}]})

    with client_for(handler) as c:
        assert len(search_core("tema", api_key="segredo", client=c)) == 1


def test_core_sem_chave_nao_manda_authorization():
    def handler(request):
        assert "Authorization" not in request.headers
        return httpx.Response(200, json={"results": []})

    with client_for(handler) as c:
        assert search_core("tema", client=c) == []


def test_core_limite_atingido_vira_runtime_error():
    with client_for(lambda r: httpx.Response(429)) as c:
        with pytest.raises(RuntimeError, match="CORE_API_KEY"):
            search_core("tema", client=c)


# --- arXiv --------------------------------------------------------------------
def test_arxiv_monta_consulta_com_todas_as_palavras():
    assert arxiv_search_query("deep learning!") == "all:deep AND all:learning"
    assert arxiv_search_query("  ") == ""


def test_arxiv_parse_feed():
    [h] = parse_arxiv_feed(ARXIV_FEED)
    assert h.title == "Deep learning for education"
    assert h.pdf_url == "https://arxiv.org/pdf/2101.00001v1"
    assert h.doi == "10.1000/xyz" and h.year == 2021
    assert h.authors == "Ana Silva, Bob Lee"


def test_arxiv_xml_invalido_vira_value_error():
    with pytest.raises(ValueError, match="arXiv"):
        parse_arxiv_feed("<feed")


def test_arxiv_busca_usa_https_e_parametros():
    def handler(request):
        assert request.url.scheme == "https" and request.url.host == "export.arxiv.org"
        assert request.url.params["search_query"] == "all:ensino"
        return httpx.Response(200, text=ARXIV_FEED)

    with client_for(handler) as c:
        assert len(search_arxiv("ensino", client=c)) == 1


def test_throttle_espera_o_intervalo_entre_pedidos():
    now = [100.0]
    waits = []

    def sleep(s):
        waits.append(s)
        now[0] += s

    t = _Throttle(3.0, clock=lambda: now[0])
    t.wait(sleep)  # primeiro pedido: não espera
    now[0] += 1.0
    t.wait(sleep)  # 1 s depois: espera os 2 s que faltam
    assert waits == [pytest.approx(2.0)]


# --- SciELO por coleção ---------------------------------------------------------
@pytest.mark.parametrize(
    "text, host",
    [
        ("http://www.scielo.br/scielo.php?pid=S1", "www.scielo.br"),
        ("https://www.scielo.org.mx/scielo.php?script=sci_arttext", "www.scielo.org.mx"),
        ("https://scielo.pt/x", "scielo.pt"),
        ("https://www.scielosp.org/article/x", "www.scielosp.org"),
        ("https://search.scielo.org/?q=x", ""),
        ("https://example.org/scielo", ""),
    ],
)
def test_scielo_host(text, host):
    assert parsing.scielo_host(text) == host


def test_scielo_pdf_no_site_da_colecao_do_artigo():
    pid = "S0185-26982020000100001"
    h = hit(doi="", paper_id=pid, landing_url=f"https://www.scielo.org.mx/scielo.php?pid={pid}")
    assert scielo_fallback_url(h).startswith("https://www.scielo.org.mx/scielo.php?script=sci_pdf")


def test_scielo_sem_host_supoe_brasil_so_com_doi_10_1590():
    pid = "S0101-32622019000100001"
    assert "www.scielo.br" in scielo_fallback_url(hit(doi=f"10.1590/{pid}"))
    assert scielo_fallback_url(hit(doi="", paper_id=pid)) == ""


def test_resolve_pdf_url_scielo_de_outra_colecao():
    pid = "S0717-95022020000100001"
    h = hit(doi="", paper_id=pid, landing_url=f"https://www.scielo.cl/scielo.php?pid={pid}")
    with client_for(lambda r: httpx.Response(404)) as c:
        assert "www.scielo.cl" in resolve_pdf_url(h, "eu@ufrn.br", client=c)


def test_oasisbr_guarda_link_da_colecao():
    def handler(request):
        return httpx.Response(200, json={"records": [{
            "id": "r1", "title": "A",
            "urls": [{"url": "https://outro.org/x"},
                     {"url": "https://www.scielo.org.ar/scielo.php?pid=S0325-00752020000100001"}],
        }]})

    from ipeia_academico.search.catalogs import search_oasisbr

    with client_for(handler) as c:
        [h] = search_oasisbr("x", client=c)
    assert parsing.scielo_host(h.landing_url) == "www.scielo.org.ar"


# --- mescla -------------------------------------------------------------------
def test_interleave_alterna_as_fontes():
    a = [hit(paper_id="a1"), hit(paper_id="a2"), hit(paper_id="a3")]
    b = [hit(paper_id="b1")]
    assert [h.paper_id for h in interleave([a, b])] == ["a1", "b1", "a2", "a3"]


def test_merge_remove_duplicado_por_doi_e_completa_pdf():
    sem_pdf = hit(paper_id="x", doi="10.1/A", source="oasisbr")
    com_pdf = hit(paper_id="y", doi="10.1/a", pdf_url="https://x.org/a.pdf", source="openalex")
    [h] = merge_hits([[sem_pdf], [com_pdf]], 10)
    assert h.source == "oasisbr" and h.pdf_url == "https://x.org/a.pdf"


def test_merge_remove_duplicado_por_titulo_quando_falta_doi():
    t = "Educação inclusiva no ensino superior brasileiro"
    groups = [[hit(paper_id="1", title=t)], [hit(paper_id="2", title=t.upper() + ".", doi="10.9/x")]]
    merged = merge_hits(groups, 10)
    assert len(merged) == 1 and merged[0].doi == "10.9/x"


def test_merge_nao_junta_titulos_curtos_diferentes_artigos():
    merged = merge_hits([[hit(paper_id="1", title="Editorial")], [hit(paper_id="2", title="Editorial")]], 10)
    assert len(merged) == 2


def test_merge_respeita_limite_total():
    groups = [[hit(paper_id=f"{g}{i}") for i in range(5)] for g in "ab"]
    assert len(merge_hits(groups, 3)) == 3


# --- fontes e orquestração ------------------------------------------------------
def test_normalize_sources_ordem_fixa_e_erro_para_desconhecida():
    assert normalize_sources(["crossref", " OASISBR "]) == ("oasisbr", "crossref")
    assert normalize_sources(None) == DEFAULT_SOURCES
    assert normalize_sources(["", " "]) == DEFAULT_SOURCES
    with pytest.raises(UnknownSourceError, match="annas"):
        normalize_sources(["annas"])


def _multi_source_handler(request):
    host = request.url.host
    if host == "oasisbr.ibict.br":
        record = {"id": "o1", "title": "Artigo do Oasisbr sobre educação"}
        return httpx.Response(200, json={"records": [record]})
    if host == "api.openalex.org":
        return httpx.Response(200, json={"results": [OPENALEX_WORK]})
    if host == "export.arxiv.org":
        return httpx.Response(200, text=ARXIV_FEED)
    return httpx.Response(503)


def test_search_academic_mescla_varias_fontes_em_paralelo():
    with client_for(_multi_source_handler) as c:
        hits, note = search_academic("educação", client=c)
    assert {h.source for h in hits} == {"oasisbr", "openalex", "arxiv"}
    assert hits[0].source == "oasisbr"  # prioridade brasileira no topo
    assert "Oasisbr (IBICT): 1" in note and "OpenAlex: 1" in note
    assert "CORE indisponível" in note


def test_search_academic_consulta_so_as_fontes_escolhidas():
    called = []

    def handler(request):
        called.append(request.url.host)
        return _multi_source_handler(request)

    with client_for(handler) as c:
        hits, _ = search_academic("educação", sources=["openalex"], client=c)
    assert called == ["api.openalex.org"]
    assert [h.source for h in hits] == ["openalex"]


def test_search_academic_todas_falham():
    with client_for(lambda r: httpx.Response(500)) as c:
        with pytest.raises(SearchError, match="OpenAlex indisponível"):
            search_academic("tema", client=c)


def test_search_academic_xml_quebrado_do_arxiv_nao_derruba_as_outras():
    def handler(request):
        if request.url.host == "export.arxiv.org":
            return httpx.Response(200, text="<quebrado")
        return _multi_source_handler(request)

    with client_for(handler) as c:
        hits, note = search_academic("educação", client=c)
    assert hits and "arXiv indisponível" in note


# --- configuração ---------------------------------------------------------------
def test_config_le_chaves_e_fontes():
    cfg = load_config(
        {"OPENALEX_API_KEY": "k1", "CORE_API_KEY": "k2", "SEARCH_SOURCES": "openalex, oasisbr"}, Path("/tmp")
    )
    assert cfg.openalex_api_key == "k1" and cfg.core_api_key == "k2"
    assert cfg.search_sources == ("oasisbr", "openalex")


def test_config_fontes_vazias_usa_todas():
    assert load_config({}, Path("/tmp")).search_sources == DEFAULT_SOURCES


def test_config_fonte_desconhecida_e_erro_claro():
    with pytest.raises(ConfigError, match="SEARCH_SOURCES"):
        load_config({"SEARCH_SOURCES": "oasisbr,capes"}, Path("/tmp"))
