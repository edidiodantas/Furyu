"""Leitura dos perfis em disco (perfis/*.toml)."""

from pathlib import Path

import pytest

from ipeia_academico.profile_store import list_profiles, load_profile, validate_profile_name
from ipeia_academico.writing_profile import DEFAULT_PROFILE, ProfileError

REPO_PROFILES = Path(__file__).resolve().parent.parent / "perfis"

VALID = """
nome = "Teste"
[estilo]
instrucoes = "Escreva com frases curtas e tom didático."
[texto]
palavras_por_secao = 500
"""


def test_perfil_padrao_do_repositorio_e_igual_ao_do_codigo():
    # Mantém perfis/padrao.toml e DEFAULT_PROFILE em sincronia.
    assert load_profile(REPO_PROFILES, "padrao") == DEFAULT_PROFILE


def test_carrega_perfil_valido(tmp_path):
    (tmp_path / "meu.toml").write_text(VALID, encoding="utf-8")
    p = load_profile(tmp_path, "meu")
    assert p.name == "Teste" and p.section_words == 500
    assert list_profiles(tmp_path) == ["meu"]


def test_perfil_inexistente(tmp_path):
    with pytest.raises(ProfileError, match="não encontrado"):
        load_profile(tmp_path, "nada")


def test_toml_com_erro_de_sintaxe(tmp_path):
    (tmp_path / "ruim.toml").write_text("nome = \n", encoding="utf-8")
    with pytest.raises(ProfileError, match="sintaxe"):
        load_profile(tmp_path, "ruim")


def test_erro_de_validacao_cita_o_arquivo(tmp_path):
    (tmp_path / "apa.toml").write_text(VALID + 'estilo_citacao = "APA"\n', encoding="utf-8")
    with pytest.raises(ProfileError, match=r"apa\.toml.*ABNT"):
        load_profile(tmp_path, "apa")


def test_arquivo_grande_demais(tmp_path):
    (tmp_path / "grande.toml").write_text("#" * (65 * 1024), encoding="utf-8")
    with pytest.raises(ProfileError, match="grande demais"):
        load_profile(tmp_path, "grande")


@pytest.mark.parametrize("name", ["", "../etc/passwd", "Meu Perfil", "a/b", ".oculto", "x" * 42])
def test_nomes_invalidos(name):
    with pytest.raises(ProfileError, match="inválido"):
        validate_profile_name(name)


def test_list_profiles_pasta_inexistente(tmp_path):
    assert list_profiles(tmp_path / "nao-existe") == []
