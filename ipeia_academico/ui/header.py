"""Topo da tela: logo IPeia, nome, status em uma linha e botão Configurações."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import streamlit as st

from ipeia_academico.ui.settings_model import StatusChip

# Topo enxuto: título menor que antes (3.2rem) e sem a barra padrão do Streamlit.
_CSS = """
body { font-family: 'Ubuntu', sans-serif; }
[data-testid="stIconMaterial"] { font-family: 'Material Symbols Rounded' !important; }
header[data-testid="stHeader"] { display: none !important; }
.block-container { padding-top: 1rem !important; padding-bottom: 0.5rem !important; max-width: 1100px; }
.app-title { font-family: 'Ubuntu', sans-serif; font-weight: 700; font-size: 2rem;
              color: #1f77b4; line-height: 1.1; margin: 0; }
"""


def inject_css(fonts_css: str) -> None:
    st.html(f"<style>{fonts_css}{_CSS}</style>")


def render_header(
    app_name: str,
    logo_path: Path,
    chip: StatusChip,
    on_open_settings: Callable[[], None],
) -> None:
    logo_col, title_col, settings_col = st.columns([1, 7, 2], vertical_alignment="center")
    with logo_col:
        st.image(str(logo_path), width=64)
    with title_col:
        st.markdown(f'<div class="app-title">{app_name}</div>', unsafe_allow_html=True)
        st.badge(chip.text, icon=":material/check_circle:" if chip.ok else ":material/error:",
                 color="green" if chip.ok else "red")
    with settings_col:
        if st.button("Configurações", icon=":material/settings:", use_container_width=True,
                     help="Motor de IA, fontes de busca, perfil de escrita, acervo e status técnico"):
            on_open_settings()
