<p align="center"><img src="assets/logo-ipeia.png" alt="Logo IPeia" width="180"></p>

# IPeia Acadêmico

Pesquisa, leitura e escrita acadêmica no seu computador, com IA **100% local** (Ollama), sem custo de API e sem enviar seus arquivos para a nuvem.

Você monta um **acervo** com artigos e livros (PDF, TXT, MD, HTML), busca artigos em acesso aberto (Oasisbr/IBICT, OpenAlex, CORE, arXiv, Semantic Scholar, Crossref, com PDFs pelo Unpaywall e pela SciELO) e faz perguntas. As respostas trazem citações dos seus documentos e podem ser baixadas em Markdown para usar na escrita.

Construído sobre o [PaperQA2](https://github.com/Future-House/paper-qa) (Apache 2.0), com interface em Streamlit.

> **Atenção acadêmica:** a IA pode errar ou atribuir uma ideia ao documento errado. Confira cada citação no texto original antes de usá-la em um trabalho.

## Documentação

| Documento | Conteúdo |
| --- | --- |
| [docs/REQUISITOS.md](docs/REQUISITOS.md) | Especificação de requisitos (RF/RNF, casos de uso, arquitetura) |
| [docs/ANALISE-TECNICA.md](docs/ANALISE-TECNICA.md) | Revisão do código: falhas encontradas, correções e pendências |
| [INSTALAR-WINDOWS.md](INSTALAR-WINDOWS.md) | Instalação no Windows 11 |
| [INSTALAR-DEEPIN.md](INSTALAR-DEEPIN.md) | Instalação no Deepin/Linux com pendrive |
| [FUNCOES.txt](FUNCOES.txt) | O que cada parte da tela faz |

## Início rápido (Linux / macOS)

```bash
# 1. Ollama (ou configure outro motor de IA no .env, veja "Trocar o motor de IA")
ollama pull qwen3.5:4b

# 2. App
git clone https://github.com/edidiodantas/Furyu.git ipeia-academico
cd ipeia-academico
python3 -m venv .venv && source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cp .env.example .env        # edite CONTACT_EMAIL se quiser usar o Unpaywall

# 3. Rodar
streamlit run app.py        # abre em http://localhost:8501
```

No Windows, use `install-windows.bat` e `rodar-windows.bat` ([guia](INSTALAR-WINDOWS.md)).

## Estrutura

```
app.py                      Interface Streamlit (só tela)
ipeia_academico/
  config.py                 Lê e valida o .env
  providers.py              Catálogo de provedores de IA (Ollama, OpenAI, Anthropic...)
  llm_settings.py           Settings do PaperQA2 para o provedor escolhido
  llm_health.py             Diz se a IA configurada está pronta
  ollama_health.py          Checa se o Ollama e o modelo estão disponíveis
  library.py                Acervo persistente: arquivos, índice (docs.pkl) e manifesto
  research_service.py       Regra de negócio: indexar, perguntar e guardar referências
  writing_service.py        Modos de escrita: resumo de documento e texto por seções
  academic_prompts.py       Instruções em português acadêmico e parâmetros de cada modo
  writing_profile.py        Perfil de escrita do Texto acadêmico: validação (funções puras)
  source_check.py           Conferir fontes: frase citada x trecho do documento (funções puras)
  source_check_service.py   Conferir fontes: junta frases, trechos e embeddings
  profile_store.py          Lê os perfis de perfis/*.toml
  abnt.py                   Referências e citações ABNT (funções puras)
  citations.py              Troca as chaves do PaperQA2 por (Sobrenome, ano, p. X)
  ui/                       Telas: modos de escrita e formulário da referência
  async_runner.py           Event loop único para chamar o PaperQA2 a partir do Streamlit
  search/                   Busca em catálogos abertos e download de PDF
    catalogs.py             Oasisbr, Semantic Scholar, Crossref
    openalex.py             OpenAlex (só obras em acesso aberto)
    core_ac.py              CORE (repositórios abertos)
    arxiv.py                arXiv (preprints; respeita 1 pedido a cada 3 s)
    sources.py              Registro das fontes (SEARCH_SOURCES no .env)
    merge.py                Mescla e remove duplicados (funções puras)
    capes.py                Links de busca no Portal CAPES (só monta a URL; não acessa o portal)
    unpaywall.py            PDF aberto pelo DOI
    download.py             Download com limite de tamanho e checagem %PDF
    parsing.py              Extração de metadados e link SciELO por coleção (funções puras)
    service.py              Fontes em paralelo + mescla + Unpaywall
  export.py                 Exporta o resultado para Markdown
  ui_helpers.py             Funções puras da interface
perfis/                     Perfis de escrita (padrao.toml é o padrão)
tests/                      Testes unitários (pytest), sem rede e sem Ollama
docs/                       Requisitos e análise técnica
scripts/, *.bat, docker/    Instalação e execução
```

## Testes

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Os testes usam dublês (sem rede, sem Ollama). O teste de `llm_settings` é pulado se o `paper-qa` não estiver instalado.

## Modos de escrita e ABNT

Na seção 3 da tela há três modos:

| Modo | O que faz | Como busca no acervo |
| --- | --- | --- |
| **Pergunta** | Resposta curta (padrão de cerca de 300 palavras) | Os trechos mais parecidos com a pergunta, de todo o acervo |
| **Resumo de documento** | Resumo acadêmico de um documento: objetivo, método, resultados e conclusões | Só trechos do documento escolhido (15 trechos) |
| **Texto acadêmico** | Texto com as seções que você escolher (padrão: Introdução, Desenvolvimento, Considerações finais) | Uma busca própria para cada seção |

As instruções da IA pedem português do Brasil, norma culta e linguagem impessoal, sem inventar dados.

**Perfil de escrita (estilo do Texto acadêmico).** O estilo do modo *Texto acadêmico* vem de um arquivo em `perfis/`, sem mexer no código:

1. Copie `perfis/padrao.toml` para `perfis/<seu-nome>.toml` (letras minúsculas, números, `-` ou `_`).
2. Ajuste `instrucoes` (como escrever), `exemplos` (até 3 parágrafos seus, para a IA imitar), `palavras_por_secao` e `secoes_padrao`.
3. No `.env`, coloque `WRITING_PROFILE=<seu-nome>` e reinicie o app.

O perfil muda **só o estilo**. Citações e referências seguem sempre a ABNT: o app recusa um perfil com campos desconhecidos, com instruções sobre citação, referência, ABNT ou NBR, ou com exemplos que tenham citações (Autor, ano). As regras de citação ficam fixas no fim das instruções da IA, e quem formata a ABNT continua sendo o código. Os modos Pergunta e Resumo não usam o perfil.

**Citações e referências.** Em *Dados da referência (ABNT)* (seção 1) você informa autor, título, ano, editora ou periódico de cada documento. Com isso, o app troca as marcas de citação da IA por **(Silva, 2020, p. 15)** e monta a lista de **REFERÊNCIAS** em ordem alfabética. Quem formata é o código, não a IA, então o formato sai certo mesmo com modelo pequeno. PDFs baixados pela busca já vêm com os dados do catálogo, para você conferir.

- A citação segue a NBR 10520:2023, que usa o sobrenome em maiúsculas e minúsculas. Se a sua instituição ainda pede (SILVA, 2020), use `CITATION_UPPERCASE=true` no `.env`.
- Documento sem dados preenchidos aparece com o nome interno e com o aviso "[dados ABNT não preenchidos]".
- Arquivos `.txt`, `.md` e `.html` não têm página, então a citação sai sem "p.".
- **Revise sempre.** O formato das referências segue a NBR 6023:2018 nos casos mais comuns (livro, artigo e documento on-line). A IA pode citar o trecho errado, então confira as páginas no original.

**Conferir fontes.** Depois de gerar uma resposta, um resumo ou um texto acadêmico, o botão *Conferir fontes* mostra, para cada frase com citação, o trecho do documento anexado que a sustenta (documento e página; arquivos .txt e .md não têm página) e a semelhança entre a frase e o trecho. As frases ficam marcadas como ✅ sustentada, 🟡 parcial, 🔴 fraca ou ⛔ fonte inexistente (a IA inventou a marca de citação). A semelhança é calculada com o mesmo modelo de embedding do acervo; é um **indicador**, não uma prova, e os limites (`SOURCE_CHECK_SUPPORTED`, `SOURCE_CHECK_PARTIAL` no `.env`) ainda não foram calibrados. A conferência só lê: não muda o texto, as citações nem as referências. Dá para baixar o resultado em .md.

Não é preciso anexar as normas da ABNT ao acervo: tudo o que está no acervo vira fonte de citação.

## Trocar o motor de IA

O motor de IA é trocável **só pelo `.env`**, sem mexer no código (regra obrigatória dos projetos IPeia). A ligação com os provedores é feita pelo LiteLLM, que o PaperQA2 já usa.

| `LLM_PROVIDER` | Onde roda | Chave (variável de ambiente) | Exemplo de `LLM_MODEL` |
| --- | --- | --- | --- |
| `ollama` (padrão) | Seu PC | nenhuma | `qwen3.5:4b`, `llama3.2:3b` |
| `openai_compatible` | Seu PC ou servidor (LM Studio, vLLM, llama.cpp) | opcional | nome do modelo carregado; exige `LLM_API_BASE` |
| `anthropic` | Nuvem | `ANTHROPIC_API_KEY` | `claude-opus-5-5`, `claude-sonnet-5-5` |
| `openai` | Nuvem | `OPENAI_API_KEY` | modelo da sua conta |
| `gemini` | Nuvem | `GEMINI_API_KEY` | modelo da sua conta |
| `openrouter` | Nuvem | `OPENROUTER_API_KEY` | `fornecedor/modelo` |

Outras opções no `.env`:

- `SUMMARY_LLM_MODEL`: um modelo mais barato só para resumir os trechos.
- `EMBEDDING_MODEL`: o padrão é `st-BAAI/bge-m3` (Padrão IPEIA), local e multilíngue. `ollama/bge-m3` é o mesmo modelo via Ollama. Se trocar o embedding, o app pede para reindexar. Para rodar sem internet, aponte `HF_HOME` para o cache onde o bge-m3 já está e use `HF_HUB_OFFLINE=1`.
- `CHUNK_TOKENS` e `CHUNK_OVERLAP_TOKENS`: os documentos enviados são recortados em trechos de até 512 tokens do bge-m3, com 64 de sobreposição.
- `READY_CHUNKS_FILE`: JSONL do Indexador RAG. O botão **Importar trechos prontos**, em **Configurações › Acervo**, põe esses trechos no acervo sem recortar de novo, com as figuras, tabelas e fórmulas, que aparecem junto da resposta.
- `ANSWER_LENGTH`, `EVIDENCE_K` e `ANSWER_MAX_SOURCES`: com modelos maiores, aumente-os para respostas mais longas e com mais fontes.

**Privacidade:** com um provedor na nuvem, trechos dos documentos e as perguntas são enviados a ele. A tela mostra um aviso quando isso acontece.

Os quatro papéis de LLM do PaperQA2 (resposta, resumo, agente e enriquecimento) são configurados juntos em `ipeia_academico/llm_settings.py`. Se algum ficasse sem configuração, o PaperQA2 usaria a OpenAI por padrão. `tests/test_llm_settings.py` garante que isso não acontece.

## Onde ficam os dados

| O quê | Onde (padrão) |
| --- | --- |
| Arquivos enviados/baixados | `documentos/` (`PDF_DIR`) |
| Índice do acervo | `.pqa/acervo/docs.pkl` e `.pqa/acervo/manifest.json` (`PQA_HOME`) |

O índice usa `pickle` (forma de salvar documentada pelo PaperQA2). **Nunca carregue um `docs.pkl` recebido de outra pessoa**, porque pickle pode executar código. Se atualizar o `paper-qa` e o índice deixar de abrir, use "Apagar índice" em **Configurações › Acervo** e reindexe.

## Docker (opcional)

```bash
docker compose up --build    # http://localhost:8501
```

As portas ficam presas a `127.0.0.1`. Docker não deixa o LLM mais rápido.

## Problemas comuns

| Problema | Solução |
| --- | --- |
| Erro pedindo OpenAI / GPT-4o | Rode `python -m pytest tests/test_llm_settings.py` e confira `LLM_PROVIDER` |
| "Falta a chave ..." | Preencha a chave do provedor escolhido no `.env` |
| `Connection refused :11434` | Inicie o Ollama e teste `ollama list` |
| Modelo não encontrado | `ollama pull <modelo do .env>` |
| Resposta em inglês | Ajuste `ANSWER_LANGUAGE` no `.env`; modelos pequenos às vezes ignoram |
| Embedding lento na 1ª vez | Download do modelo HuggingFace na primeira indexação |
| Índice ilegível após atualizar | "Apagar índice" e reindexar |

## Licença e créditos

Interface e código do `ipeia_academico/`: [edidiodantas](https://github.com/edidiodantas). Este repositório ainda não tem arquivo de licença. PaperQA2: FutureHouse, licença Apache 2.0.
