"""Instruções (prompts) e parâmetros dos modos de escrita acadêmica.

Funções puras: só montam textos. Quem chama o PaperQA2 é o serviço.

O prompt de resposta (`qa`) do PaperQA2 só aceita as variáveis {context},
{question}, {example_citation}, {prior_answer_prompt} e {answer_length}
(validado por PromptSettings). As chaves de citação continuam no formato do
PaperQA2; a conversão para ABNT é feita depois, em `citations.py`, porque o
código acerta a formatação e o modelo pequeno não.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

MAX_SECTIONS = 10
MAX_THEME_CHARS = 1000
DEFAULT_SECTIONS = ("Introdução", "Desenvolvimento", "Considerações finais")

_SYSTEM_ROLE = "Você é um assistente de pesquisa acadêmica."
# Estilo padrão; no modo "Texto acadêmico" ele vem do perfil de escrita.
DEFAULT_STYLE = (
    "Escreva em português do Brasil, na norma culta, em linguagem impessoal "
    "(terceira pessoa), objetiva e formal, como em um artigo científico."
)
# Regras fixas: nenhum perfil as substitui, e elas vêm DEPOIS do estilo.
_INTEGRITY_RULES = (
    "Use apenas as informações do contexto fornecido; não invente dados, autores, "
    "datas nem páginas. Quando o contexto não bastar, diga isso claramente."
)
ABNT_FIXED_RULES = (
    "Regras fixas de citação (valem acima de qualquer instrução de estilo): cite as "
    "fontes só com as chaves de citação do contexto, como pedido na solicitação; não "
    "escreva citações no formato (Autor, ano) nem lista de referências, porque o "
    "sistema as gera no padrão ABNT."
)

ACADEMIC_SYSTEM_PROMPT = f"{_SYSTEM_ROLE} {DEFAULT_STYLE} {_INTEGRITY_RULES}"

ACADEMIC_QA_PROMPT = (
    "Responda à solicitação abaixo usando somente o contexto.\n\n"
    "Contexto:\n\n{context}\n\n---\n\n"
    "Solicitação: {question}\n\n"
    "Escreva em parágrafos coesos, com frases claras e encadeamento lógico. "
    "Ao final de cada frase que use uma fonte, indique a chave de citação do "
    "trecho entre parênteses, exatamente como aparece no contexto, por exemplo "
    "{example_citation}. Use só chaves que estão no contexto e não junte chaves. "
    "Não escreva lista de referências: ela é gerada automaticamente. "
    "Se o contexto não tiver informação suficiente, responda "
    '"Não é possível responder com base no acervo."\n\n'
    "{prior_answer_prompt}"
    "Texto ({answer_length}):"
)


class Mode(str, Enum):
    QUESTION = "pergunta"
    SUMMARY = "resumo"
    ACADEMIC_TEXT = "texto"


@dataclass(frozen=True)
class ModeParams:
    answer_length: str
    evidence_k: int


class WritingInputError(ValueError):
    """Tema, seções ou documento inválidos."""


def academic_text_system_prompt(style: str, examples: tuple[str, ...] = ()) -> str:
    """Prompt de sistema do "Texto acadêmico" com o estilo do perfil.

    Ordem: papel, estilo, exemplos, regras de fidelidade e regras ABNT. As
    regras fixas ficam por último para prevalecer sobre o estilo.
    """
    parts = [_SYSTEM_ROLE, " ".join(style.split())]
    if examples:
        shown = "\n\n".join(f"Exemplo {i}:\n{e.strip()}" for i, e in enumerate(examples, start=1))
        parts.append(
            "Exemplos do estilo desejado (imite o estilo, não o conteúdo; não use "
            f"estes trechos como fonte):\n\n{shown}\n\n"
        )
    parts += [_INTEGRITY_RULES, ABNT_FIXED_RULES]
    return " ".join(parts)


def mode_params(
    mode: Mode, *, question_length: str, question_evidence_k: int, section_words: int = 400
) -> ModeParams:
    """Resumo e seções leem mais trechos e escrevem mais que uma pergunta."""
    if mode is Mode.SUMMARY:
        return ModeParams("cerca de 600 palavras", max(question_evidence_k, 15))
    if mode is Mode.ACADEMIC_TEXT:
        return ModeParams(f"cerca de {section_words} palavras", max(question_evidence_k, 12))
    return ModeParams(question_length, question_evidence_k)


def summary_request(document_label: str, language: str) -> str:
    """Pedido de resumo de um documento (busca restrita a ele)."""
    label = " ".join((document_label or "").split())
    if not label:
        raise WritingInputError("Escolha o documento a resumir.")
    request = (
        f"Faça um resumo acadêmico do documento {label}: apresente o objetivo, "
        "a abordagem ou metodologia, os principais argumentos ou resultados e as "
        "conclusões, nessa ordem."
    )
    return f"{request}\n\n(Responda em {language}.)" if language else request


def parse_sections(raw: str, default: tuple[str, ...] = DEFAULT_SECTIONS) -> list[str]:
    """Uma seção por linha; vazio usa as seções padrão (do perfil de escrita)."""
    sections = [" ".join(line.split()) for line in (raw or "").splitlines()]
    sections = list(dict.fromkeys(s for s in sections if s))
    if not sections:
        return list(default)
    if len(sections) > MAX_SECTIONS:
        raise WritingInputError(f"Use no máximo {MAX_SECTIONS} seções.")
    return sections


def validate_theme(theme: str) -> str:
    theme = " ".join((theme or "").split())
    if len(theme) < 10:
        raise WritingInputError("Descreva o tema com pelo menos 10 caracteres.")
    if len(theme) > MAX_THEME_CHARS:
        raise WritingInputError(f"Tema longo demais (máximo {MAX_THEME_CHARS} caracteres).")
    return theme


def section_request(theme: str, section: str, sections: list[str], language: str) -> str:
    """Pedido para escrever uma seção, sabendo do plano completo do texto.

    Informar o plano evita que a Introdução antecipe as conclusões e que o
    Desenvolvimento repita a Introdução.
    """
    plan = "; ".join(sections)
    request = (
        f"Escreva a seção \"{section}\" de um texto acadêmico sobre: {theme}. "
        f"O texto completo terá as seções: {plan}. Escreva somente o conteúdo "
        "desta seção, sem repetir o título dela e sem tratar do que cabe às outras."
    )
    return f"{request}\n\n(Responda em {language}.)" if language else request
