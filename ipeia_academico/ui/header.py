"""Topo da tela: logo IPeia, nome, status em uma linha e botão Configurações."""

from __future__ import annotations

import html
from collections.abc import Callable
from pathlib import Path

import streamlit as st

from ipeia_academico.ui.settings_model import StatusChip

# Marca IPeia em destaque: logo grande e nome nas duas cores da logo (azul e laranja).
# Botões e abas maiores para ler bem em tela de notebook.
BRAND_BLUE = "#1f77b4"
BRAND_ORANGE = "#e08a1e"
LOGO_WIDTH = 150

_CSS = f"""
body {{ font-family: 'Ubuntu', sans-serif; }}
[data-testid="stIconMaterial"] {{ font-family: 'Material Symbols Rounded' !important; }}
header[data-testid="stHeader"] {{ display: none !important; }}
.block-container {{ padding-top: 1.2rem !important; padding-bottom: 0.5rem !important; max-width: 1240px; }}
.app-title {{ font-family: 'Ubuntu', sans-serif; font-weight: 700; font-size: 3.4rem; line-height: 1.05;
              margin: 0; color: {BRAND_BLUE}; }}
.app-title .accent {{ color: {BRAND_ORANGE}; }}
.app-tagline {{ font-size: 1.15rem; color: #555; margin: .25rem 0 .5rem 0; }}
.stButton button, .stLinkButton a, .stFormSubmitButton button, .stDownloadButton button {{
    min-height: 3rem; padding: .5rem 1.2rem; font-size: 1.05rem; }}
.stButton button p, .stLinkButton a p, .stFormSubmitButton button p, .stDownloadButton button p {{
    font-size: 1.05rem; }}
[data-testid="stWidgetLabel"] p {{ font-size: 1.05rem; }}
[data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea {{ font-size: 1.1rem; }}
[data-testid="stButtonGroup"] button {{ min-height: 2.8rem; padding: .4rem 1.1rem; }}
[data-testid="stButtonGroup"] button p {{ font-size: 1.05rem; }}
[data-testid="stTab"] p {{ font-size: 1.2rem; font-weight: 500; }}
[data-testid="stTabs"] [data-baseweb="tab-list"] {{ gap: 1.5rem; }}
"""


def title_html(app_name: str) -> str:
    """ "IPeia Acadêmico" -> "IPeia" em azul e "Acadêmico" em laranja (texto escapado)."""
    first, _, rest = html.escape(app_name.strip()).partition(" ")
    return f'{first} <span class="accent">{rest}</span>' if rest else first


def inject_css(fonts_css: str) -> None:
    st.html(f"<style>{fonts_css}{_CSS}</style>")


def render_header(
    app_name: str,
    logo_path: Path,
    chip: StatusChip,
    tagline: str,
    on_open_settings: Callable[[], None],
) -> None:
    logo_col, title_col, settings_col = st.columns([2, 6, 3], vertical_alignment="center")
    with logo_col:
        st.image(str(logo_path), width=LOGO_WIDTH)
    with title_col:
        st.markdown(f'<div class="app-title">{title_html(app_name)}</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="app-tagline">{tagline}</div>', unsafe_allow_html=True)
        st.badge(chip.text, icon=":material/check_circle:" if chip.ok else ":material/error:",
                 color="green" if chip.ok else "red")
    with settings_col:
        if st.button("Configurações", icon=":material/settings:", use_container_width=True,
                     help="Motor de IA, fontes de busca, perfil de escrita, acervo e status técnico"):
            on_open_settings()
