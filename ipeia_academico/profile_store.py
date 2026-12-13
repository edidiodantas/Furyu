"""Leitura dos perfis de escrita em disco (pasta `perfis/`, arquivos .toml).

Só faz I/O e converte erros de leitura em ProfileError. A validação do
conteúdo fica em `writing_profile.parse_profile`.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from ipeia_academico.writing_profile import ProfileError, WritingProfile, parse_profile

DEFAULT_PROFILE_NAME = "padrao"
MAX_PROFILE_BYTES = 64 * 1024
# Nome simples: impede caminhos como "../../etc/x" em WRITING_PROFILE.
_PROFILE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


def validate_profile_name(name: str) -> str:
    name = (name or "").strip()
    if not _PROFILE_NAME_RE.match(name):
        raise ProfileError(
            f"Nome de perfil inválido: {name!r}. Use letras minúsculas, números, - ou _ "
            "(o nome do arquivo sem .toml)."
        )
    return name


def profile_path(directory: Path, name: str) -> Path:
    return directory / f"{validate_profile_name(name)}.toml"


def load_profile(directory: Path, name: str) -> WritingProfile:
    """Lê e valida `<directory>/<name>.toml`."""
    path = profile_path(directory, name)
    if not path.is_file():
        raise ProfileError(f"Perfil de escrita não encontrado: {path}")
    if path.stat().st_size > MAX_PROFILE_BYTES:
        raise ProfileError(f"Perfil grande demais (máximo {MAX_PROFILE_BYTES // 1024} KB): {path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ProfileError(f"Não foi possível ler {path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ProfileError(f"Erro de sintaxe em {path.name}: {exc}") from exc
    try:
        return parse_profile(data)
    except ProfileError as exc:
        raise ProfileError(f"{path.name}: {exc}") from exc


def list_profiles(directory: Path) -> list[str]:
    """Nomes dos perfis disponíveis (arquivos .toml com nome válido)."""
    if not directory.is_dir():
        return []
    return sorted(p.stem for p in directory.glob("*.toml") if _PROFILE_NAME_RE.match(p.stem))
