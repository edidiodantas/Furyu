"""O que a área de Configurações mostra (funções puras, sem Streamlit).

A tela principal mostra só o essencial; os detalhes técnicos (motor de IA,
fontes de busca, perfil de escrita, pastas, status) ficam aqui, montados como
linhas "rótulo: valor" para a view só desenhar. Assim dá para testar o
conteúdo sem abrir o navegador.
"""

from __future__ import annotations

from dataclasses import dataclass

from ipeia_academico.config import AppConfig, is_valid_contact_email
from ipeia_academico.ollama_health import OllamaHealth
from ipeia_academico.writing_profile import WritingProfile

NOT_SET = "não definido"
HOW_TO_CHANGE_ENV = "Para mudar, edite o arquivo .env na pasta do programa e reinicie o app."


@dataclass(frozen=True)
class SettingsRow:
    label: str
    value: str
    code: bool = False  # True: mostrar como código (nomes de modelo, caminhos, URLs)


@dataclass(frozen=True)
class StatusChip:
    """Resumo de uma linha para o topo da tela."""

    ok: bool
    text: str


def status_chip(health: OllamaHealth, n_documents: int, *, is_local: bool) -> StatusChip:
    """Ex.: "IA pronta · 3 documentos" ou "IA indisponível · 0 documentos"."""
    if n_documents < 0:
        raise ValueError("n_documents não pode ser negativo")
    ia = "IA pronta" if health.ok else "IA indisponível"
    docs = "1 documento" if n_documents == 1 else f"{n_documents} documentos"
    parts = [ia, docs] + ([] if is_local else ["IA na nuvem"])
    return StatusChip(ok=health.ok, text=" · ".join(parts))


def privacy_notice(config: AppConfig) -> str | None:
    if config.is_local:
        return None
    return (
        "Privacidade: com IA ou embedding na nuvem, trechos dos seus documentos e as "
        "perguntas são enviados ao provedor configurado no .env."
    )


def engine_rows(config: AppConfig) -> list[SettingsRow]:
    rows = [
        SettingsRow("Provedor", config.provider.name),
        SettingsRow("Modelo de IA (lê e escreve)", config.llm_name, code=True),
        SettingsRow("Servidor", config.llm_api_base or "padrão do provedor", code=bool(config.llm_api_base)),
    ]
    if config.summary_llm_model and config.summary_llm_model != config.llm_model:
        rows.append(SettingsRow("Modelo para resumir trechos", config.summary_llm_name, code=True))
    rows += [
        SettingsRow("Embeddings (busca dos trechos)", config.embedding_model, code=True),
        SettingsRow(
            "Tamanho dos trechos",
            f"até {config.chunk_tokens} tokens, {config.chunk_overlap_tokens} de sobreposição",
        ),
        SettingsRow("Idioma das respostas", config.answer_language),
        SettingsRow("Tamanho das respostas", config.answer_length),
        SettingsRow("Trechos lidos por pergunta", str(config.evidence_k)),
        SettingsRow("Onde roda", "no seu computador" if config.is_local else "na nuvem (veja o aviso)"),
    ]
    return rows


def search_rows(config: AppConfig, labels: dict[str, str]) -> list[SettingsRow]:
    """`labels` vem de SOURCE_LABELS (injetado para não acoplar ao registro de busca)."""
    active = ", ".join(labels.get(name, name) for name in config.search_sources) or "nenhuma"
    email = config.contact_email if is_valid_contact_email(config.contact_email) else NOT_SET
    return [
        SettingsRow("Fontes consultadas (ao mesmo tempo)", active),
        SettingsRow("E-mail de contato (Unpaywall)", email),
        SettingsRow("Chave OpenAlex", _key_state(config.openalex_api_key)),
        SettingsRow("Chave CORE", _key_state(config.core_api_key)),
        SettingsRow("Chave Semantic Scholar", _key_state(config.semantic_scholar_key)),
    ]


def search_tips(config: AppConfig) -> list[str]:
    tips = [
        "Só fontes legais de acesso aberto, sem login. O Unpaywall serve só para achar PDF aberto; "
        "artigo com paywall não é baixado.",
        "Portal CAPES: os botões só abrem a busca no seu navegador (entre pelo Acesso CAFe). "
        "O programa não acessa nem baixa nada do portal.",
    ]
    if not is_valid_contact_email(config.contact_email):
        tips.append("Defina um e-mail real em CONTACT_EMAIL no .env para o Unpaywall achar mais PDFs.")
    return tips


def profile_rows(config: AppConfig, profile: WritingProfile) -> list[SettingsRow]:
    rows = [
        SettingsRow("Perfil em uso", f"{profile.name} ({config.writing_profile})"),
        SettingsRow("Palavras por seção", f"cerca de {profile.section_words}"),
        SettingsRow("Seções padrão", "; ".join(profile.default_sections)),
        SettingsRow("Pasta dos perfis", str(config.profiles_dir), code=True),
        SettingsRow("Citações e referências", "sempre ABNT (não muda com o perfil)"),
    ]
    if profile.description:
        rows.insert(1, SettingsRow("Descrição", profile.description))
    return rows


def storage_rows(config: AppConfig, n_documents: int) -> list[SettingsRow]:
    return [
        SettingsRow("Documentos indexados", str(n_documents)),
        SettingsRow("Pasta dos arquivos", str(config.pdf_dir), code=True),
        SettingsRow("Pasta do índice", str(config.library_dir), code=True),
        SettingsRow("Trechos do Indexador RAG", str(config.ready_chunks_file), code=True),
    ]


def _key_state(value: str) -> str:
    # Nunca mostra a chave: só diz se existe.
    return "preenchida" if (value or "").strip() else NOT_SET
