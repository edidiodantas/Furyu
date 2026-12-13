"""IPeia Acadêmico: interface Streamlit (camada de entrada).

Só cuida de tela e de ligar as peças. Regra de negócio fica em
`ipeia_academico/research_service.py`; acesso a disco em `library.py`;
rede em `ipeia_academico/search/`.
"""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# O .env é lido antes de importar o PaperQA2: HF_HOME e HF_HUB_OFFLINE (cache do bge-m3)
# só valem se estiverem no ambiente quando o huggingface_hub é importado.
load_dotenv(Path(__file__).resolve().parent / ".env")

from paperqa import Docs

from ipeia_academico.async_runner import BackgroundLoop
from ipeia_academico.chunking import TokenRechunker, load_hf_encoder
from ipeia_academico.config import AppConfig, ConfigError, load_config
from ipeia_academico.library import LibraryError, LibraryRepository
from ipeia_academico.llm_health import check_llm
from ipeia_academico.llm_settings import build_settings, settings_for_mode
from ipeia_academico.ollama_health import OllamaHealth
from ipeia_academico.profile_store import load_profile
from ipeia_academico.research_service import ResearchService
from ipeia_academico.search import SOURCE_LABELS
from ipeia_academico.source_check import Thresholds
from ipeia_academico.source_check_service import SourceChecker
from ipeia_academico.ui import search_view, writing_modes
from ipeia_academico.ui.header import inject_css, render_header
from ipeia_academico.ui.library_view import render_library
from ipeia_academico.ui.settings_model import status_chip
from ipeia_academico.ui.settings_view import SettingsContext, open_settings
from ipeia_academico.writing_profile import ProfileError, WritingProfile
from ipeia_academico.writing_service import AcademicWriter

ROOT = Path(__file__).resolve().parent
APP_NAME = "IPeia Acadêmico"
TAGLINE = "Pesquisa e escrita acadêmica com IA, a partir do seu acervo."
# Logo oficial IPeia (obrigatória em todos os projetos).
LOGO_PATH = ROOT / "assets" / "logo-ipeia.png"
FAVICON_PATH = ROOT / "assets" / "favicon-ipeia.png"


# ---------------------------------------------------------------------------
# Inicialização (uma vez por processo)
# ---------------------------------------------------------------------------
def _bootstrap_config() -> AppConfig:
    load_dotenv(ROOT / ".env")
    config = load_config(os.environ, ROOT)
    # Evita uso acidental da OpenAI quando outro provedor foi escolhido.
    if config.provider.api_key_env != "OPENAI_API_KEY" and not config.embedding_model.startswith(
        ("text-embedding", "openai/")
    ):
        os.environ.pop("OPENAI_API_KEY", None)
    config.pdf_dir.mkdir(parents=True, exist_ok=True)
    config.pqa_home.mkdir(parents=True, exist_ok=True)
    os.environ["PQA_HOME"] = str(config.pqa_home.resolve())
    return config


@st.cache_resource
def get_loop() -> BackgroundLoop:
    return BackgroundLoop()


@st.cache_resource
def get_service(_config: AppConfig) -> ResearchService:
    """Um serviço por processo: o acervo é carregado do disco só uma vez."""
    repo = LibraryRepository(
        _config.library_dir, _config.pdf_dir, Docs, embedding_model=_config.embedding_model
    )
    rechunker = TokenRechunker(
        lambda: load_hf_encoder(_config.chunk_tokenizer),
        max_tokens=_config.chunk_tokens,
        overlap=_config.chunk_overlap_tokens,
    )
    return ResearchService(
        repo,
        repo.load_docs(),
        build_settings(_config),
        citation_uppercase=_config.citation_uppercase,
        rechunker=rechunker,
    )


@st.cache_resource
def get_source_checker(_config: AppConfig, _service: ResearchService) -> SourceChecker:
    """Usa o mesmo modelo de embedding do acervo para comparar frase e trecho."""
    embedding_model = build_settings(_config).get_embedding_model()
    return SourceChecker(
        embedding_model.embed_documents,
        lambda raw, session: _service.format_raw(raw, session).text,
        Thresholds(_config.source_check_supported, _config.source_check_partial),
    )


@st.cache_resource
def get_profile(_config: AppConfig) -> WritingProfile:
    """Perfil de escrita (WRITING_PROFILE). Lido uma vez; reinicie o app após editar."""
    return load_profile(_config.profiles_dir, _config.writing_profile)


def make_writer(config: AppConfig, service: ResearchService, profile: WritingProfile) -> AcademicWriter:
    base = build_settings(config)
    return AcademicWriter(service, lambda mode: settings_for_mode(base, config, mode, profile), profile)


@st.cache_data(ttl=30, show_spinner=False)
def get_llm_health(_config: AppConfig) -> OllamaHealth:
    # Cache de 30 s: antes a checagem rodava a cada clique e travava até 3 s
    # quando o Ollama estava desligado.
    return check_llm(_config, os.environ)


def init_session_state() -> None:
    search_view.init_state()
    writing_modes.init_state()
    # Arquivos que falharam nesta sessão: não reprocessar a cada rerun.
    st.session_state.setdefault("failed_uploads", set())


# ---------------------------------------------------------------------------
# Tela
# ---------------------------------------------------------------------------
def render_broken_library(config: AppConfig, exc: LibraryError) -> None:
    """Acervo ilegível: oferece apagar o índice sem precisar mexer em pastas."""
    st.error(str(exc))
    if st.checkbox("Entendi: apagar o índice (os arquivos em documentos/ ficam)"):
        if st.button("Apagar índice e recomeçar", type="primary"):
            LibraryRepository(config.library_dir, config.pdf_dir, Docs).reset()
            get_service.clear()
            st.rerun()


def _clear_screen() -> None:
    writing_modes.clear_result()
    search_view.clear_results()


def render_main(
    config: AppConfig, service: ResearchService, profile: WritingProfile, health: OllamaHealth
) -> None:
    run = get_loop().run
    settings = SettingsContext(
        config, health, profile, service, SOURCE_LABELS, run, on_library_reset=_clear_screen
    )
    chip = status_chip(health, len(service.list_documents()), is_local=config.is_local)
    render_header(APP_NAME, LOGO_PATH, chip, TAGLINE, lambda: open_settings(settings))
    if not health.ok:
        # Sem a IA os botões ficam desligados: o motivo precisa estar à vista.
        st.error(f"{health.message} Veja **Configurações › Status técnico**.")

    write_tab, search_tab, library_tab = st.tabs(
        ["Perguntar e escrever", "Buscar artigos", "Meus documentos"], key="main_tab"
    )
    with write_tab:
        writer = make_writer(config, service, profile)
        writing_modes.render_modes(config, service, writer, health.ok, run)
        writing_modes.render_result(config, lambda: get_source_checker(config, service), run)
    with search_tab:
        search_view.render_search(config, service, run, health.ok)
    with library_tab:
        render_library(service, run, health.ok)


def main() -> None:
    st.set_page_config(
        page_title=APP_NAME,
        page_icon=str(FAVICON_PATH),
        layout="wide",
        initial_sidebar_state="collapsed",
        menu_items={
            "Get help": None,
            "Report a bug": None,
            "About": f"{APP_NAME}: pesquisa acadêmica com IA local.",
        },
    )
    inject_css((ROOT / "assets" / "fonts.css").read_text(encoding="utf-8"))
    try:
        config = _bootstrap_config()
    except ConfigError as exc:
        st.error(f"Erro no .env: {exc}")
        st.stop()

    init_session_state()
    health = get_llm_health(config)
    try:
        service = get_service(config)
    except LibraryError as exc:
        render_broken_library(config, exc)
        st.stop()
    try:
        profile = get_profile(config)
    except ProfileError as exc:
        st.error(f"Erro no perfil de escrita: {exc}")
        st.stop()

    render_main(config, service, profile, health)


main()
