"""Telas enxutas desenhadas de verdade pelo Streamlit (AppTest, sem navegador)."""

from streamlit.testing.v1 import AppTest


def _header_app():
    from pathlib import Path

    import streamlit as st

    from ipeia_academico.ui.header import render_header
    from ipeia_academico.ui.settings_model import StatusChip

    logo = Path("assets/logo-ipeia.png")
    render_header("IPeia Acadêmico", logo, StatusChip(True, "IA pronta · 2 documentos"),
                  "Pesquisa acadêmica", lambda: st.session_state.update(aberto=True))


def test_topo_tem_botao_configuracoes_e_status():
    at = AppTest.from_function(_header_app).run()
    assert not at.exception
    labels = [b.label for b in at.button]
    assert labels == ["Configurações"]
    at.button[0].click().run()
    assert at.session_state["aberto"] is True


def _settings_app():
    from pathlib import Path
    from types import SimpleNamespace

    from ipeia_academico.config import load_config
    from ipeia_academico.ollama_health import OllamaHealth
    from ipeia_academico.ui.settings_view import SettingsContext, open_settings
    from ipeia_academico.writing_profile import DEFAULT_PROFILE

    cfg = load_config({"READY_CHUNKS_FILE": "/nao/existe.jsonl"}, Path("/projeto"))
    service = SimpleNamespace(list_documents=lambda: [], reset_library=lambda: None)
    ctx = SettingsContext(cfg, OllamaHealth(False, "Ollama inacessível"), DEFAULT_PROFILE, service,
                          {"oasisbr": "Oasisbr (IBICT)"}, run=lambda c: c, on_library_reset=lambda: None)
    open_settings(ctx)


def test_configuracoes_reune_o_que_saiu_da_tela_principal():
    at = AppTest.from_function(_settings_app).run()
    assert not at.exception
    assert [t.label for t in at.tabs] == [
        "Motor de IA", "Fontes de busca", "Perfil de escrita", "Acervo", "Status técnico"
    ]
    text = " ".join(m.value for m in at.markdown)
    assert "st-BAAI/bge-m3" in text and "Oasisbr (IBICT)" in text and "/projeto/documentos" in text
    assert [e.value for e in at.error] == ["Ollama inacessível"]
    # Apagar índice continua exigindo a confirmação.
    assert next(b for b in at.button if b.label == "Apagar índice").disabled


def _search_app():
    from pathlib import Path
    from types import SimpleNamespace

    import streamlit as st

    from ipeia_academico.config import load_config
    from ipeia_academico.ui import search_view

    search_view.init_state()
    if not st.session_state.search_hits:
        st.session_state.search_hits = [
            SimpleNamespace(title="Educação inclusiva", year=2020, authors="Silva, A.", venue="Rev.",
                            source="openalex", doi="10.1/x", abstract="Resumo longo.", paper_id="p1",
                            has_open_pdf=False),
        ]
        st.session_state.search_note = "OpenAlex"
    search_view.render_search(load_config({}, Path("/projeto")), service=None, run=None, llm_ok=True)


def test_resultado_enxuto_mantem_botoes_capes_e_resumo_recolhido():
    at = AppTest.from_function(_search_app).run()
    assert not at.exception
    assert [e.label for e in at.expander] == ["Resumo do artigo"]
    no_pdf = next(b for b in at.button if b.label == "Sem PDF aberto")
    assert no_pdf.disabled
    # Autores, revista, fonte e DOI numa linha só (escapados para Markdown).
    assert any("openalex · DOI: 10" in c.value and "Silva, A" in c.value for c in at.caption)


def test_titulo_da_marca_em_duas_cores_e_escapado():
    from ipeia_academico.ui.header import title_html

    assert title_html("IPeia Acadêmico") == 'IPeia <span class="accent">Acadêmico</span>'
    assert title_html("IPeia") == "IPeia"
    assert "<script>" not in title_html("IPeia <script>")
