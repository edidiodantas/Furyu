"""Links para o Portal de Periódicos CAPES (funções puras, sem rede).

O programa NÃO consulta o portal: as normas de uso (§3.8) proíbem robôs e
download sistemático, e o acesso a conteúdo assinado é por login
institucional (CAFe). Aqui só se monta a URL da busca; quem abre é o
navegador do usuário, que entra com a própria conta da instituição.

Formato conferido em links reais do portal publicados por usuários:
  /index.php/acervo/buscador.html?q=formacao+inicial
  /index.php/acervo/buscador.html?q=all:contains(...)&source=all&mode=advanced
"""

from __future__ import annotations

from urllib.parse import urlencode

CAPES_SEARCH = "https://www.periodicos.capes.gov.br/index.php/acervo/buscador.html"
# Evita URLs enormes (e erros do servidor) com textos colados por engano.
MAX_QUERY_CHARS = 300


def _clean(text: str) -> str:
    return " ".join((text or "").split())[:MAX_QUERY_CHARS].strip()


def capes_search_url(query: str) -> str:
    """URL da busca simples do portal com os termos já preenchidos ("" se vazio)."""
    q = _clean(query)
    if not q:
        return ""
    return f"{CAPES_SEARCH}?{urlencode({'q': q})}"


def capes_title_url(title: str) -> str:
    """Busca pelo título exato (entre aspas), para achar um artigo específico."""
    t = _clean(title).replace('"', "")[: MAX_QUERY_CHARS - 2].strip()  # cabe com as aspas
    if not t or t.lower() == "sem título":
        return ""
    return capes_search_url(f'"{t}"')
