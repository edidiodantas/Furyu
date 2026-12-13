"""Perfil de escrita do modo "Texto acadêmico" (funções puras, sem I/O).

O perfil muda só o ESTILO: instruções de redação, exemplos do jeito de
escrever, palavras por seção e seções padrão. Citações e referências seguem
a ABNT e NÃO são configuráveis pelo perfil, por três travas:

1. Chaves desconhecidas são recusadas (não há campo de citação no perfil).
2. As instruções não podem tratar de citação, referência, ABNT ou NBR, e os
   exemplos não podem conter citações "(Autor, ano)": o modelo copiaria o
   formato e deixaria de usar as chaves que o código converte para ABNT.
3. As regras de citação ficam fixas no prompt, depois do estilo
   (`academic_prompts.academic_text_system_prompt`), e a formatação ABNT
   continua sendo feita pelo código em `citations.py`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ipeia_academico.academic_prompts import DEFAULT_SECTIONS, DEFAULT_STYLE, MAX_SECTIONS

MAX_NAME_CHARS = 80
MAX_DESCRIPTION_CHARS = 300
MIN_INSTRUCTIONS_CHARS = 20
MAX_INSTRUCTIONS_CHARS = 3000
MAX_EXAMPLES = 3
MAX_EXAMPLE_CHARS = 1500
MAX_SECTION_TITLE_CHARS = 120
MIN_SECTION_WORDS = 100
MAX_SECTION_WORDS = 2000
DEFAULT_SECTION_WORDS = 400

_ALLOWED_KEYS = {
    "": {"nome", "descricao", "estilo", "texto"},
    "estilo": {"instrucoes", "exemplos"},
    "texto": {"palavras_por_secao", "secoes_padrao"},
}
# Termos que só cabem às regras fixas de citação (comparação sem acento e em minúsculas).
# "referencial teórico" é permitido; "referência(s)" não.
_CITATION_TERMS = re.compile(r"\b(cit[aeo]\w*|referencias?|abnt|nbr|bibliograf\w*|et al)\b")
# "(Silva, 2020)", "(SILVA, 2020, p. 3)", "(Silva 2020a)": parênteses com um ano.
_PAREN_YEAR = re.compile(r"\([^()]*\b(1[5-9]\d{2}|20\d{2})[a-z]?\b[^()]*\)")
_ACCENTS = str.maketrans("áàâãéêíóôõúüç", "aaaaeeiooouuc")


class ProfileError(ValueError):
    """Perfil de escrita inválido."""


@dataclass(frozen=True)
class WritingProfile:
    name: str
    instructions: str
    examples: tuple[str, ...] = ()
    section_words: int = DEFAULT_SECTION_WORDS
    default_sections: tuple[str, ...] = DEFAULT_SECTIONS
    description: str = ""


DEFAULT_PROFILE = WritingProfile(
    name="Padrão IPeia",
    description="Texto acadêmico impessoal e formal, como em artigo científico.",
    instructions=DEFAULT_STYLE,
)


def parse_profile(data: Mapping[str, Any]) -> WritingProfile:
    """Valida o conteúdo de um perfil (já lido do TOML) e monta o WritingProfile."""
    if not isinstance(data, Mapping):
        raise ProfileError("O perfil deve ser uma tabela TOML.")
    _check_keys(data, "")
    style = _table(data, "estilo", required=True)
    text = _table(data, "texto", required=False)
    _check_keys(style, "estilo")
    _check_keys(text, "texto")
    return WritingProfile(
        name=_text(data, "nome", MAX_NAME_CHARS, required=True),
        description=_text(data, "descricao", MAX_DESCRIPTION_CHARS, required=False),
        instructions=_instructions(style),
        examples=_examples(style),
        section_words=_section_words(text),
        default_sections=_sections(text),
    )


def _check_keys(table: Mapping[str, Any], section: str) -> None:
    unknown = sorted(set(table) - _ALLOWED_KEYS[section])
    if unknown:
        where = f"[{section}]" if section else "no perfil"
        raise ProfileError(
            f"Campo(s) desconhecido(s) {where}: {', '.join(unknown)}. "
            "O perfil só define estilo; citações e referências seguem a ABNT e não são configuráveis."
        )


def _table(data: Mapping[str, Any], key: str, *, required: bool) -> Mapping[str, Any]:
    value = data.get(key)
    if value is None:
        if required:
            raise ProfileError(f"Falta a seção [{key}] no perfil.")
        return {}
    if not isinstance(value, Mapping):
        raise ProfileError(f"[{key}] deve ser uma seção (tabela) do TOML.")
    return value


def _text(data: Mapping[str, Any], key: str, maximum: int, *, required: bool) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ProfileError(f"{key} deve ser texto.")
    value = " ".join(value.split())
    if required and not value:
        raise ProfileError(f"{key} está vazio.")
    if len(value) > maximum:
        raise ProfileError(f"{key} longo demais (máximo {maximum} caracteres).")
    _reject_braces(key, value)
    return value


def _reject_braces(key: str, value: str) -> None:
    # Chaves { } seriam lidas como variáveis do template do PaperQA2.
    if "{" in value or "}" in value:
        raise ProfileError(f"{key} não pode conter chaves {{ }}.")


def _normalize(value: str) -> str:
    return value.lower().translate(_ACCENTS)


def _instructions(style: Mapping[str, Any]) -> str:
    value = _text(style, "instrucoes", MAX_INSTRUCTIONS_CHARS, required=True)
    if len(value) < MIN_INSTRUCTIONS_CHARS:
        raise ProfileError(f"estilo.instrucoes curto demais (mínimo {MIN_INSTRUCTIONS_CHARS} caracteres).")
    match = _CITATION_TERMS.search(_normalize(value))
    if match:
        raise ProfileError(
            f"estilo.instrucoes não pode tratar de citações ou referências (encontrado: {match.group(0)!r}). "
            "Elas seguem a ABNT e são geradas pelo sistema."
        )
    return value


def _examples(style: Mapping[str, Any]) -> tuple[str, ...]:
    raw = style.get("exemplos", [])
    if not isinstance(raw, list) or not all(isinstance(e, str) for e in raw):
        raise ProfileError("estilo.exemplos deve ser uma lista de textos.")
    examples = tuple(e.strip() for e in raw if e.strip())
    if len(examples) > MAX_EXAMPLES:
        raise ProfileError(f"Use no máximo {MAX_EXAMPLES} exemplos.")
    for i, example in enumerate(examples, start=1):
        key = f"estilo.exemplos[{i}]"
        if len(example) > MAX_EXAMPLE_CHARS:
            raise ProfileError(f"{key} longo demais (máximo {MAX_EXAMPLE_CHARS} caracteres).")
        _reject_braces(key, example)
        if _PAREN_YEAR.search(example):
            raise ProfileError(
                f"{key} contém uma citação entre parênteses com ano. Retire as citações dos exemplos: "
                "o sistema gera as citações no padrão ABNT."
            )
    return examples


def _section_words(text: Mapping[str, Any]) -> int:
    value = text.get("palavras_por_secao", DEFAULT_SECTION_WORDS)
    # bool é subclasse de int no Python: `true` não pode virar 1 palavra.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProfileError("texto.palavras_por_secao deve ser um número inteiro.")
    if not MIN_SECTION_WORDS <= value <= MAX_SECTION_WORDS:
        raise ProfileError(
            f"texto.palavras_por_secao deve estar entre {MIN_SECTION_WORDS} e {MAX_SECTION_WORDS}."
        )
    return value


def _sections(text: Mapping[str, Any]) -> tuple[str, ...]:
    raw = text.get("secoes_padrao", list(DEFAULT_SECTIONS))
    if not isinstance(raw, list) or not all(isinstance(s, str) for s in raw):
        raise ProfileError("texto.secoes_padrao deve ser uma lista de textos.")
    sections = tuple(dict.fromkeys(" ".join(s.split()) for s in raw if s.strip()))
    if not sections:
        raise ProfileError("texto.secoes_padrao está vazia.")
    if len(sections) > MAX_SECTIONS:
        raise ProfileError(f"Use no máximo {MAX_SECTIONS} seções padrão.")
    for title in sections:
        if len(title) > MAX_SECTION_TITLE_CHARS:
            raise ProfileError(f"Título de seção longo demais: {title[:40]}…")
        _reject_braces("texto.secoes_padrao", title)
    return sections
