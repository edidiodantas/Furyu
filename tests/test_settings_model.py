"""O que a área de Configurações mostra (sem Streamlit)."""

from dataclasses import replace
from pathlib import Path

import pytest

from ipeia_academico.config import load_config
from ipeia_academico.ollama_health import OllamaHealth
from ipeia_academico.search import SOURCE_LABELS
from ipeia_academico.ui import settings_model as model
from ipeia_academico.writing_profile import DEFAULT_PROFILE

ROOT = Path("/projeto")
OK = OllamaHealth(True, "Ollama ok")
OFF = OllamaHealth(False, "Ollama inacessível")


def _as_dict(rows):
    return {r.label: r.value for r in rows}


# --- status do topo --------------------------------------------------------
def test_status_pronto_com_plural():
    chip = model.status_chip(OK, 3, is_local=True)
    assert chip == model.StatusChip(True, "IA pronta · 3 documentos")


def test_status_singular_e_indisponivel():
    chip = model.status_chip(OFF, 1, is_local=True)
    assert not chip.ok
    assert chip.text == "IA indisponível · 1 documento"


def test_status_avisa_quando_ia_na_nuvem():
    assert model.status_chip(OK, 0, is_local=False).text.endswith("· IA na nuvem")


def test_status_recusa_contagem_negativa():
    with pytest.raises(ValueError):
        model.status_chip(OK, -1, is_local=True)


# --- motor de IA ------------------------------------------------------------
def test_motor_mostra_modelo_embedding_e_servidor():
    rows = model.engine_rows(load_config({}, ROOT))
    data = _as_dict(rows)
    assert data["Provedor"] == "ollama"
    assert data["Modelo de IA (lê e escreve)"].startswith("ollama/")
    assert data["Servidor"] == "http://localhost:11434"
    assert data["Embeddings (busca dos trechos)"] == "st-BAAI/bge-m3"
    assert data["Onde roda"] == "no seu computador"
    assert all(r.code for r in rows if r.label in ("Servidor", "Embeddings (busca dos trechos)"))


def test_motor_so_mostra_modelo_de_resumo_quando_diferente():
    cfg = load_config({}, ROOT)
    assert "Modelo para resumir trechos" not in _as_dict(model.engine_rows(cfg))
    other = load_config({"SUMMARY_LLM_MODEL": "llama3.2:3b"}, ROOT)
    assert _as_dict(model.engine_rows(other))["Modelo para resumir trechos"] == "ollama/llama3.2:3b"


def test_nuvem_tem_aviso_de_privacidade_e_local_nao():
    assert model.privacy_notice(load_config({}, ROOT)) is None
    cloud = load_config({"LLM_PROVIDER": "anthropic", "LLM_MODEL": "claude-sonnet-5-5"}, ROOT)
    assert "Privacidade" in model.privacy_notice(cloud)
    assert _as_dict(model.engine_rows(cloud))["Servidor"] == "padrão do provedor"


# --- fontes de busca --------------------------------------------------------
def test_fontes_usam_rotulos_e_nunca_mostram_chaves():
    cfg = load_config({"OPENALEX_API_KEY": "segredo-123", "SEARCH_SOURCES": "oasisbr,arxiv"}, ROOT)
    rows = model.search_rows(cfg, SOURCE_LABELS)
    data = _as_dict(rows)
    assert data["Fontes consultadas (ao mesmo tempo)"] == "Oasisbr (IBICT), arXiv"
    assert data["Chave OpenAlex"] == "preenchida"
    assert data["Chave CORE"] == model.NOT_SET
    assert not any("segredo-123" in r.value for r in rows)


def test_email_placeholder_aparece_como_nao_definido_e_gera_dica():
    cfg = replace(load_config({}, ROOT), contact_email="voce@exemplo.com")
    assert _as_dict(model.search_rows(cfg, SOURCE_LABELS))["E-mail de contato (Unpaywall)"] == model.NOT_SET
    assert any("CONTACT_EMAIL" in t for t in model.search_tips(cfg))


def test_email_valido_sem_dica():
    cfg = replace(load_config({}, ROOT), contact_email="pesquisa@ufxx.br")
    data = _as_dict(model.search_rows(cfg, SOURCE_LABELS))
    assert data["E-mail de contato (Unpaywall)"] == "pesquisa@ufxx.br"
    assert not any("CONTACT_EMAIL" in t for t in model.search_tips(cfg))


def test_fonte_sem_rotulo_usa_o_nome():
    cfg = replace(load_config({}, ROOT), search_sources=("nova",))
    assert _as_dict(model.search_rows(cfg, {}))["Fontes consultadas (ao mesmo tempo)"] == "nova"


# --- perfil e acervo --------------------------------------------------------
def test_perfil_mostra_estilo_e_trava_abnt():
    cfg = load_config({}, ROOT)
    data = _as_dict(model.profile_rows(cfg, DEFAULT_PROFILE))
    assert data["Perfil em uso"].endswith("(padrao)")
    assert data["Palavras por seção"] == f"cerca de {DEFAULT_PROFILE.section_words}"
    assert "ABNT" in data["Citações e referências"]


def test_perfil_com_descricao_mostra_logo_apos_o_nome():
    profile = replace(DEFAULT_PROFILE, description="Tom de tese")
    rows = model.profile_rows(load_config({}, ROOT), profile)
    assert [r.label for r in rows[:2]] == ["Perfil em uso", "Descrição"]


def test_acervo_mostra_pastas_e_contagem():
    cfg = load_config({}, ROOT)
    data = _as_dict(model.storage_rows(cfg, 7))
    assert data["Documentos indexados"] == "7"
    assert data["Pasta dos arquivos"] == str(ROOT / "documentos")
    assert data["Pasta do índice"] == str(ROOT / ".pqa" / "acervo")
