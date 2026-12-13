"""IPeia Acadêmico: interface Streamlit (camada de entrada).

Só cuida de tela e de ligar as peças. Regra de negócio fica em
`ipeia_academico/research_service.py`; acesso a disco em `library.py`;
rede em `ipeia_academico/search/`.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# O .env é lido antes de importar o PaperQA2: HF_HOME e HF_HUB_OFFLINE (cache do bge-m3)
# só valem se estiverem no ambiente quando o huggingface_hub é importado.
load_dotenv(Path(__file__).resolve().parent / ".env")

from paperqa import Docs

from ipeia_academico.abnt import BibReferenceError, prefill_from_catalog
from ipeia_academico.async_runner import BackgroundLoop
from ipeia_academico.chunking import TokenRechunker, load_hf_encoder
from ipeia_academico.config import AppConfig, ConfigError, load_config
from ipeia_academico.library import (
    ALLOWED_EXTENSIONS,
    InvalidDocumentError,
    LibraryError,
    LibraryRepository,
    sha256_bytes,
)
from ipeia_academico.llm_health import check_llm
from ipeia_academico.llm_settings import build_settings, settings_for_mode
from ipeia_academico.ollama_health import OllamaHealth
from ipeia_academico.profile_store import load_profile
from ipeia_academico.research_service import IndexOutcome, ResearchService
from ipeia_academico.search import (
    SOURCE_LABELS,
    SearchError,
    download_pdf,
    resolve_pdf_url,
    safe_pdf_filename,
    search_academic,
)
from ipeia_academico.search.capes import capes_search_url, capes_title_url
from ipeia_academico.source_check import Thresholds
from ipeia_academico.source_check_service import SourceChecker
from ipeia_academico.ui import writing_modes
from ipeia_academico.ui.reference_form import render_reference_form
from ipeia_academico.ui_helpers import escape_markdown, hit_button_key
from ipeia_academico.writing_profile import ProfileError, WritingProfile
from ipeia_academico.writing_service import AcademicWriter

ROOT = Path(__file__).resolve().parent
APP_NAME = "IPeia Acadêmico"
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
    st.session_state.setdefault("search_hits", [])
    st.session_state.setdefault("search_note", "")
    writing_modes.init_state()
    # Arquivos que falharam nesta sessão: não reprocessar a cada rerun.
    st.session_state.setdefault("failed_uploads", set())


# ---------------------------------------------------------------------------
# Seções da tela
# ---------------------------------------------------------------------------
def render_header(config: AppConfig, health: OllamaHealth) -> None:
    css = (ROOT / "assets" / "fonts.css").read_text(encoding="utf-8")
    st.html(
        f"""<style>
        {css}
        body {{ font-family: 'Ubuntu', sans-serif; }}
        [data-testid="stIconMaterial"] {{ font-family: 'Material Symbols Rounded' !important; }}
        header[data-testid="stHeader"] {{ display: none !important; }}
        .block-container {{ padding-top: 1rem !important; padding-bottom: 0.5rem !important; }}
        .app-title {{ font-family: 'Ubuntu', sans-serif; font-weight: 700; font-size: 3.2rem;
                      color: #1f77b4; line-height: 1.1; margin: 0 0 .2rem 0; }}
        </style>"""
    )
    logo_col, title_col = st.columns([1, 6], vertical_alignment="center")
    with logo_col:
        st.image(str(LOGO_PATH), width=110)
    with title_col:
        st.markdown(f'<div class="app-title">{APP_NAME}</div>', unsafe_allow_html=True)
    st.caption("Pesquisa, leitura e escrita acadêmica com IA local, a partir do seu acervo.")
    st.caption(
        f"IA: `{config.llm_name}` · Embeddings: `{config.embedding_model}` "
        f"(trechos de até {config.chunk_tokens} tokens)"
        + (f" · Servidor: `{config.llm_api_base}`" if config.llm_api_base else "")
    )
    if not config.is_local:
        st.warning(
            "Privacidade: com IA ou embedding na nuvem, trechos dos seus documentos e as "
            "perguntas são enviados ao provedor configurado no .env."
        )
    (st.success if health.ok else st.error)(health.message)


def render_sidebar(config: AppConfig, service: ResearchService) -> None:
    with st.sidebar:
        st.header("Acervo")
        docs = service.list_documents()
        st.caption(f"{len(docs)} documento(s) indexado(s), salvos em disco.")
        with st.expander("Ver documentos", expanded=False):
            for entry in docs:
                st.markdown(f"- **{escape_markdown(entry.docname)}**  \n  `{entry.filename}`")
        st.markdown(
            f"- **LLM (4 papéis)**: `{config.llm_name}`\n"
            f"- **Arquivos**: `{config.pdf_dir}`\n"
            f"- **Índice**: `{config.library_dir}`\n"
            f"- **Idioma das respostas**: {config.answer_language}"
        )
        st.warning("A primeira resposta pode levar minutos (carga do modelo). Não feche a aba.")

        if st.button("Limpar resposta", use_container_width=True):
            writing_modes.clear_result()
            st.session_state.search_hits = []
            st.session_state.search_note = ""
            st.rerun()

        render_ready_chunks_import(config, service)

        st.divider()
        confirm = st.checkbox("Quero apagar o índice do acervo")
        if st.button("Apagar índice", type="secondary", disabled=not confirm, use_container_width=True):
            service.reset_library()
            writing_modes.clear_result()
            st.success("Índice apagado. Os arquivos em documentos/ continuam no disco.")
            st.rerun()


def render_ready_chunks_import(config: AppConfig, service: ResearchService) -> None:
    """Importa os trechos prontos do Indexador RAG (Padrão IPEIA, PAD-04/05)."""
    st.divider()
    st.subheader("Trechos do Indexador RAG")
    path = config.ready_chunks_file
    st.caption(f"`{path}`")
    if not path.is_file():
        st.caption("Arquivo ainda não gerado. No Indexador RAG, importe no perfil 'ipeia academico'.")
        return
    st.caption("Os trechos entram como estão (sem novo recorte), com figuras, tabelas e fórmulas.")
    if st.button("Importar trechos prontos", use_container_width=True):
        with st.status("Importando e gerando embeddings…", expanded=True) as status:
            try:
                summary = get_loop().run(service.import_ready_chunks(path))
            except Exception as exc:  # noqa: BLE001 (formato, disco ou embedding)
                status.update(label="Importação falhou", state="error")
                st.error(str(exc))
                return
            status.update(
                label=(
                    f"{summary.documents} documento(s), {summary.chunks} trechos e "
                    f"{summary.images} imagens importados"
                    + (f" ({summary.replaced} substituído(s))" if summary.replaced else "")
                ),
                state="complete",
            )


def _index_file(service: ResearchService, path: Path, digest: str, source: str) -> None:
    result = get_loop().run(service.add_document(path, digest, source=source))
    if result.outcome is IndexOutcome.ALREADY_INDEXED:
        st.info(f"Já estava no acervo: {result.filename}")
    else:
        st.success(f"Indexado: {result.docname or result.filename}")


def render_upload(service: ResearchService, llm_ok: bool) -> None:
    st.subheader("1. Enviar documentos (artigos e livros)")
    exts = [e.lstrip(".") for e in ALLOWED_EXTENSIONS]
    uploaded = st.file_uploader(
        f"Selecione arquivos ({', '.join(exts)})",
        type=exts,
        accept_multiple_files=True,
        help="Os arquivos ficam no seu computador e o índice é salvo em disco.",
        disabled=not llm_ok,
    )
    for f in uploaded or []:
        data = f.getvalue()
        digest = sha256_bytes(data)
        if digest in st.session_state.failed_uploads or service.is_indexed(digest):
            continue  # Streamlit reenvia a lista a cada rerun; só processa o que é novo
        with st.status(f"Processando `{f.name}`… (pode demorar)", expanded=True) as status:
            try:
                stored = service.store_file(f.name, data)
                st.write("Extraindo texto, gerando embeddings e metadados…")
                _index_file(service, stored.path, stored.sha256, source="upload")
                status.update(label=f"Pronto: {f.name}", state="complete")
            except (InvalidDocumentError, LibraryError) as exc:
                st.session_state.failed_uploads.add(digest)
                status.update(label=f"Rejeitado: {f.name}", state="error")
                st.error(str(exc))
            except Exception as exc:  # noqa: BLE001 (erros do PaperQA/LiteLLM são variados)
                st.session_state.failed_uploads.add(digest)
                status.update(label=f"Erro ao indexar {f.name}", state="error")
                st.error(f"Falha: {exc}")
    render_reference_form(service)


def render_search(config: AppConfig, service: ResearchService, llm_ok: bool) -> None:
    st.subheader("2. Buscar artigos (acesso aberto)")
    st.caption(
        "Sem login, só fontes legais de acesso aberto, consultadas ao mesmo tempo: "
        + ", ".join(SOURCE_LABELS[n] for n in config.search_sources)
        + ". Unpaywall só para achar PDF **aberto**. Paywall não é baixado."
    )
    query = st.text_input("Tema ou título", placeholder="Ex.: educação inclusiva Brasil")
    clicked = st.button("Buscar", type="secondary")
    if not config.contact_email:
        st.caption("Dica: defina um e-mail real em CONTACT_EMAIL no `.env` para o Unpaywall achar mais PDFs.")

    if clicked:
        if not query.strip():
            st.warning("Digite um tema para buscar.")
        else:
            with st.spinner("Consultando catálogos…"):
                try:
                    hits, note = search_academic(
                        query,
                        s2_key=config.semantic_scholar_key,
                        email=config.contact_email,
                        openalex_key=config.openalex_api_key,
                        core_key=config.core_api_key,
                        sources=config.search_sources,
                    )
                    st.session_state.search_hits, st.session_state.search_note = hits, note
                except SearchError as exc:
                    st.session_state.search_hits, st.session_state.search_note = [], ""
                    st.error(str(exc))
            if not st.session_state.search_hits:
                st.info("Nenhum artigo encontrado. Tente outras palavras.")

    _render_capes_link(query)
    hits = st.session_state.search_hits
    if not hits:
        return
    n_open = sum(1 for h in hits if h.has_open_pdf)
    st.write(f"{len(hits)} resultado(s) via {st.session_state.search_note} · {n_open} com PDF aberto:")
    for i, hit in enumerate(hits):
        with st.container(border=True):
            st.markdown(f"**{escape_markdown(hit.title)}** ({hit.year or '?'})")
            if hit.authors:
                st.caption(hit.authors)
            extra = " · ".join(x for x in (hit.venue, hit.source) if x)
            if extra:
                st.caption(extra)
            if hit.doi:
                st.caption(f"DOI: {hit.doi}")
            if hit.abstract:
                st.write(hit.abstract)
            if not hit.has_open_pdf:
                st.caption(
                    "Sem PDF aberto. Baixe no site da revista ou pelo Portal CAPES "
                    "(com o login da sua instituição) e use Enviar documentos."
                )
            title_url = capes_title_url(hit.title)
            if title_url:
                st.link_button(
                    "Procurar no Portal CAPES", title_url, key=f"capes-{hit_button_key(i, hit)}"
                )
            if st.button(
                "Baixar PDF aberto e indexar",
                key=hit_button_key(i, hit),
                disabled=not (llm_ok and hit.has_open_pdf),
            ):
                _download_and_index(config, service, hit)


def _render_capes_link(query: str) -> None:
    """Só abre a busca no navegador: o app não acessa o portal (normas CAPES, §3.8)."""
    url = capes_search_url(query)
    if not url:
        return
    st.link_button("Abrir esta busca no Portal de Periódicos CAPES", url)
    st.caption(
        "Abre no seu navegador. Entre pelo **Acesso CAFe** com a conta da sua instituição "
        "para ver o conteúdo assinado. O programa não acessa nem baixa nada do portal."
    )


def _download_and_index(config: AppConfig, service: ResearchService, hit) -> None:
    with st.status("Obtendo PDF…", expanded=True) as status:
        try:
            url = resolve_pdf_url(hit, config.contact_email)
            if not url:
                raise RuntimeError("Sem PDF em acesso aberto. Baixe no site da revista.")
            path = download_pdf(url, config.pdf_dir, safe_pdf_filename(hit.title, hit.year))
            digest = sha256_bytes(path.read_bytes())
            if service.is_indexed(digest):
                path.unlink(missing_ok=True)  # mesmo conteúdo já está no acervo
                status.update(label="Este PDF já está no acervo", state="complete")
                return
            st.write("Indexando (pode demorar)…")
            _index_file(service, path, digest, source=f"download:{url}")
            _prefill_reference(service, digest, hit, url)
            status.update(label=f"Indexado: {path.name}", state="complete")
        except Exception as exc:  # noqa: BLE001
            status.update(label="Não foi possível indexar", state="error")
            st.error(str(exc))


def _prefill_reference(service: ResearchService, digest: str, hit, url: str) -> None:
    """Aproveita os dados do catálogo como referência inicial (você pode corrigir)."""
    data = prefill_from_catalog(
        title=hit.title, year=hit.year, authors=hit.authors, venue=hit.venue, doi=hit.doi, url=url,
        names_are_given_first=hit.source.startswith(("semantic-scholar", "crossref", "openalex", "arxiv")),
        today=date.today(),
    )
    try:
        service.set_reference(digest, data)
        st.caption("Dados da referência preenchidos pelo catálogo. Confira em *Dados da referência (ABNT)*.")
    except (BibReferenceError, LibraryError):
        st.caption("Preencha os dados da referência em *Dados da referência (ABNT)*.")


def render_broken_library(config: AppConfig, exc: LibraryError) -> None:
    """Acervo ilegível: oferece apagar o índice sem precisar mexer em pastas."""
    st.error(str(exc))
    if st.checkbox("Entendi: apagar o índice (os arquivos em documentos/ ficam)"):
        if st.button("Apagar índice e recomeçar", type="primary"):
            LibraryRepository(config.library_dir, config.pdf_dir, Docs).reset()
            get_service.clear()
            st.rerun()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    st.set_page_config(
        page_title=APP_NAME,
        page_icon=str(FAVICON_PATH),
        layout="wide",
        menu_items={
            "Get help": None,
            "Report a bug": None,
            "About": f"{APP_NAME}: pesquisa acadêmica com IA local.",
        },
    )
    st.logo(str(LOGO_PATH), size="large")
    try:
        config = _bootstrap_config()
    except ConfigError as exc:
        st.error(f"Erro no .env: {exc}")
        st.stop()

    init_session_state()
    health = get_llm_health(config)
    render_header(config, health)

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

    render_sidebar(config, service)
    render_upload(service, health.ok)
    render_search(config, service, health.ok)
    writer = make_writer(config, service, profile)
    writing_modes.render_modes(config, service, writer, health.ok, get_loop().run)
    writing_modes.render_result(config, lambda: get_source_checker(config, service), get_loop().run)


main()
