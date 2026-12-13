"""Janela "Configurações": tudo o que é técnico e não precisa ficar à vista.

O conteúdo vem de `settings_model` (puro). Aqui só se desenha e se ligam as
duas ações de manutenção do acervo (importar trechos e apagar o índice).
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass
from typing import Any

import streamlit as st

from ipeia_academico.config import AppConfig
from ipeia_academico.ollama_health import OllamaHealth
from ipeia_academico.research_service import ResearchService
from ipeia_academico.ui import settings_model as model
from ipeia_academico.writing_profile import WritingProfile

RunAsync = Callable[[Coroutine[Any, Any, Any]], Any]


@dataclass(frozen=True)
class SettingsContext:
    config: AppConfig
    health: OllamaHealth
    profile: WritingProfile
    service: ResearchService
    source_labels: dict[str, str]
    run: RunAsync
    on_library_reset: Callable[[], None]


@st.dialog("Configurações", width="large", icon=":material/settings:")
def open_settings(ctx: SettingsContext) -> None:
    engine, search, profile, library, status = st.tabs(
        ["Motor de IA", "Fontes de busca", "Perfil de escrita", "Acervo", "Status técnico"]
    )
    with engine:
        notice = model.privacy_notice(ctx.config)
        if notice:
            st.warning(notice)
        _rows(model.engine_rows(ctx.config))
        st.caption(model.HOW_TO_CHANGE_ENV + " Trocar o embedding exige reindexar o acervo.")
    with search:
        _rows(model.search_rows(ctx.config, ctx.source_labels))
        for tip in model.search_tips(ctx.config):
            st.caption(tip)
        st.caption(model.HOW_TO_CHANGE_ENV + " As fontes ficam em SEARCH_SOURCES.")
    with profile:
        _rows(model.profile_rows(ctx.config, ctx.profile))
        st.caption("Para mudar o estilo, edite ou crie um perfil na pasta dos perfis e ajuste "
                   "WRITING_PROFILE no .env. Reinicie o app depois.")
    with library:
        _rows(model.storage_rows(ctx.config, len(ctx.service.list_documents())))
        _ready_chunks_import(ctx)
        _reset_library(ctx)
    with status:
        (st.success if ctx.health.ok else st.error)(ctx.health.message)
        st.caption("A primeira resposta pode levar minutos (carga do modelo). Não feche a aba.")


def _rows(rows: Sequence[model.SettingsRow]) -> None:
    lines = [f"- **{r.label}:** " + (f"`{r.value}`" if r.code else r.value) for r in rows]
    st.markdown("\n".join(lines))


def _ready_chunks_import(ctx: SettingsContext) -> None:
    """Importa os trechos prontos do Indexador RAG (Padrão IPEIA, PAD-04/05)."""
    st.markdown("**Trechos do Indexador RAG**")
    path = ctx.config.ready_chunks_file
    if not path.is_file():
        st.caption("Arquivo ainda não gerado. No Indexador RAG, importe no perfil 'ipeia academico'.")
        return
    st.caption("Os trechos entram como estão (sem novo recorte), com figuras, tabelas e fórmulas.")
    if not st.button("Importar trechos prontos"):
        return
    with st.status("Importando e gerando embeddings…", expanded=True) as status:
        try:
            summary = ctx.run(ctx.service.import_ready_chunks(path))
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


def _reset_library(ctx: SettingsContext) -> None:
    st.markdown("**Apagar o índice**")
    st.caption("Os arquivos na pasta dos documentos continuam no disco; só o índice é apagado.")
    confirm = st.checkbox("Quero apagar o índice do acervo")
    if st.button("Apagar índice", disabled=not confirm):
        ctx.service.reset_library()
        ctx.on_library_reset()
        st.rerun()  # fecha a janela e redesenha a tela
