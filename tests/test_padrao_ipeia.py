"""Padrão IPEIA (PAD-01..07): bge-m3, trechos de 512 tokens, trechos prontos e imagens."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from ipeia_academico.chunk_media import cited_contexts, cited_images, images_of_text
from ipeia_academico.chunking import ChunkingError, TokenRechunker, split_texts, token_windows
from ipeia_academico.config import ConfigError, load_config
from ipeia_academico.library import LibraryRepository
from ipeia_academico.ready_chunks import (
    ReadyChunksError,
    docname_for,
    group_documents,
    import_documents,
    parse_lines,
    read_jsonl,
    text_name,
)
from ipeia_academico.research_service import ResearchService

paperqa = pytest.importorskip("paperqa")
ROOT = Path(__file__).resolve().parent.parent


def ws_encode(text):
    """Encoder de teste: um token por palavra (posições no texto)."""
    offsets, pos = [], 0
    for word in text.split():
        start = text.index(word, pos)
        offsets.append((start, start + len(word)))
        pos = start + len(word)
    return offsets


def sink_row(chunk_id, text, *, doc="d1", name="artigo_silva.pdf", index=0, pages=(1,), tmp=None, **images):
    """Linha no formato do destino "arquivo" do Indexador RAG (jsonl_sink.py)."""
    meta = {
        "artifact_id": "a1",
        "document_id": doc,
        "document_name": name,
        "document_key": name,
        "chunk_index": index,
        "pages": list(pages),
        "image_files": images.get("image_files", []),
        "figure_files": images.get("figure_files", []),
        "formula_image_files": images.get("formula_image_files", []),
        "source_file": f"/pacote/{name}",
        "extraction_method": "native",
        "ocr_used": False,
    }
    return json.dumps({"id": chunk_id, "text": text, "metadata": meta}, ensure_ascii=False)


def sparse_settings():
    return paperqa.Settings(embedding="sparse")


# --- PAD-01/02: configuração ---------------------------------------------------
def test_padrao_bge_m3_com_trechos_de_512():
    cfg = load_config({}, ROOT)
    assert cfg.embedding_model == "st-BAAI/bge-m3"
    assert cfg.is_local
    assert (cfg.chunk_tokens, cfg.chunk_overlap_tokens) == (512, 64)
    assert cfg.chunk_tokenizer == "BAAI/bge-m3"
    assert cfg.ready_chunks_file.name == "ipeia_academico_acervo.jsonl"


@pytest.mark.parametrize(
    "env",
    [
        {"CHUNK_TOKENS": "64", "CHUNK_OVERLAP_TOKENS": "64"},
        {"CHUNK_TOKENS": "9000"},  # maior que o limite de 8192 do bge-m3
        {"CHUNK_TOKENS": "abc"},
    ],
)
def test_trecho_invalido_e_recusado(env):
    with pytest.raises(ConfigError):
        load_config(env, ROOT)


# --- PAD-02: recorte por tokens ------------------------------------------------
def test_token_windows_respeita_tamanho_e_sobreposicao():
    text = " ".join(f"p{i}" for i in range(1000))
    pieces = token_windows(text, ws_encode(text), 512, 64)
    assert all(len(p.split()) <= 512 for p in pieces)
    assert pieces[0].split()[-64:] == pieces[1].split()[:64]
    assert pieces[-1].split()[-1] == "p999"


def test_token_windows_texto_curto_fica_inteiro():
    assert token_windows("um dois três", ws_encode("um dois três"), 512, 64) == ["um dois três"]


def test_token_windows_parametros_invalidos():
    with pytest.raises(ChunkingError):
        token_windows("a b", ws_encode("a b"), 10, 10)


def test_split_texts_mantem_nome_e_documento():
    doc = paperqa.types.Doc(docname="Silva2020", dockey="k", citation="Silva")
    long = paperqa.types.Text(text=" ".join(["x"] * 1200), name="Silva2020 pages 3-4", doc=doc)
    pieces = split_texts([long], ws_encode, 512, 64)
    assert len(pieces) == 3
    assert {p.name for p in pieces} == {"Silva2020 pages 3-4"}
    assert all(p.embedding is None and p.doc.dockey == "k" for p in pieces)


def test_rechunker_refaz_trechos_do_documento():
    docs = paperqa.Docs()
    doc = paperqa.types.Doc(docname="Silva2020", dockey="k", citation="Silva")
    text = paperqa.types.Text(text=" ".join(["x"] * 1200), name="Silva2020 pages 1-2", doc=doc)
    settings = sparse_settings()
    rechunker = TokenRechunker(lambda: ws_encode, max_tokens=512, overlap=64)
    asyncio.run(docs.aadd_texts([text], doc, settings=rechunker.add_settings(settings)))

    count = asyncio.run(rechunker.rechunk(docs, "Silva2020", settings))

    assert count == 3 and len(docs.texts) == 3
    assert all(len(t.text.split()) <= 512 and t.embedding is not None for t in docs.texts)
    assert docs.docnames == {"Silva2020"}
    assert {t.name for t in docs.texts} == {"Silva2020 pages 1-2"}


def test_tokenizador_real_do_bge_m3_conta_ate_512():
    """Roda só onde o tokenizador do bge-m3 já está no cache local (nunca baixa)."""
    from ipeia_academico.chunking import load_hf_encoder

    try:
        encode = load_hf_encoder("BAAI/bge-m3", local_files_only=True)  # sem rede
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"tokenizador do bge-m3 indisponível: {exc}")
    text = "A avaliação formativa acompanha a aprendizagem ao longo do processo. " * 200
    pieces = token_windows(text, encode(text), 512, 64)
    assert len(pieces) > 1
    assert all(len(encode(p)) <= 512 for p in pieces)


# --- PAD-04/05/06: trechos prontos --------------------------------------------
def test_parse_lines_le_formato_do_indexador():
    rows = [
        sink_row(
            "c1", "Texto com [FÓRMULA 1] no meio.", pages=(2, 3), formula_image_files=["/p/f1.png", None]
        ),
        "",
        sink_row("c2", "Outro trecho.", index=1, figure_files=["/p/fig.png"]),
    ]
    chunks = parse_lines(rows)
    assert [c.chunk_id for c in chunks] == ["c1", "c2"]
    assert chunks[0].page_indices == (1, 2) and chunks[0].pages == (2, 3)
    assert chunks[0].formula_image_files == ("/p/f1.png", None)
    assert chunks[1].figure_files == ("/p/fig.png",)


def test_parse_lines_aceita_page_indices():
    row = json.loads(sink_row("c1", "t"))
    del row["metadata"]["pages"]
    row["metadata"]["page_indices"] = [0, 1]
    assert parse_lines([json.dumps(row)])[0].pages == (1, 2)


def test_parse_lines_mesmo_id_vale_o_ultimo():
    chunks = parse_lines([sink_row("c1", "velho"), sink_row("c1", "novo")])
    assert [c.text for c in chunks] == ["novo"]


@pytest.mark.parametrize(
    "line, msg",
    [
        ("{não é json", "linha 1: JSON inválido"),
        (json.dumps({"id": "c1", "text": " ", "metadata": {"document_id": "d"}}), "sem id ou sem texto"),
        (json.dumps({"id": "c1", "text": "t", "metadata": {}}), "sem metadata.document_id"),
    ],
)
def test_parse_lines_rejeita_linha_ruim(line, msg):
    with pytest.raises(ReadyChunksError, match=msg):
        parse_lines([line])


def test_nomes_de_documento_e_trecho():
    assert docname_for("Artigo Silva 2020.pdf") == "Artigo_Silva_2020"
    assert docname_for("relatorio.v2") == "relatorio_v2"
    assert text_name("Silva", (3, 4)) == "Silva pages 3-4"
    assert text_name("Silva", (5,)) == "Silva pages 5"
    assert text_name("Silva", ()) == "Silva"


def _import(docs, rows):
    return asyncio.run(import_documents(docs, group_documents(parse_lines(rows)), sparse_settings()))


def test_importa_sem_recortar_e_com_metadados():
    long_text = "Trecho longo com [FÓRMULA 1: x^2] " + " ".join(["palavra"] * 3000)
    docs = paperqa.Docs()
    summary = _import(docs, [
        sink_row(
            "c1", long_text, pages=(1, 2), figure_files=["/p/fig.png"], formula_image_files=["/p/f.png"]
        ),
        sink_row("c2", "Segundo trecho.", index=1, pages=(3,)),
        sink_row("c3", "Outro documento.", doc="d2", name="livro.pdf"),
    ])

    assert (summary.documents, summary.chunks, summary.images, summary.replaced) == (2, 3, 2, 0)
    assert len(docs.texts) == 3  # nenhum trecho foi recortado de novo
    first = next(t for t in docs.texts if t.chunk_id == "c1")
    assert first.text == long_text
    assert first.name == "artigo_silva pages 1-2"
    assert first.page_indices == (0, 1)
    assert first.figure_files == ("/p/fig.png",)
    assert first.formula_image_files == ("/p/f.png",)
    assert first.source_file == "/pacote/artigo_silva.pdf"
    assert first.document_name == "artigo_silva.pdf"
    assert first.embedding is not None
    assert summary.docnames == {"d1": "artigo_silva", "d2": "livro"}


def test_reimportar_substitui_sem_duplicar():
    docs = paperqa.Docs()
    _import(docs, [sink_row("c1", "v1"), sink_row("c2", "v1", index=1)])
    summary = _import(docs, [sink_row("c1", "v2")])

    assert summary.replaced == 1
    assert [(t.chunk_id, t.text) for t in docs.texts] == [("c1", "v2")]
    assert docs.docnames == {"artigo_silva"}


def test_extras_passam_para_o_contexto_da_resposta():
    """O PaperQA2 copia o Text para o Context (core.py); as imagens têm de ir junto."""
    docs = paperqa.Docs()
    _import(docs, [sink_row("c1", "t", figure_files=["/p/fig.png"])])
    text = docs.texts[0]
    copy = paperqa.types.Text(
        doc=text.doc.model_dump(exclude={"embedding"}), **text.model_dump(exclude={"embedding", "doc"})
    )
    assert copy.figure_files == ("/p/fig.png",)
    assert hash(copy)  # extras em tupla: o PaperQA2 consegue calcular o hash


def test_servico_importa_e_grava_manifesto(tmp_path):
    jsonl = tmp_path / "ipeia_academico_acervo.jsonl"
    jsonl.write_text(sink_row("c1", "t") + "\n" + sink_row("c2", "u", doc="d2", name="livro.pdf") + "\n")
    repo = LibraryRepository(tmp_path / "acervo", tmp_path / "docs", paperqa.Docs, embedding_model="sparse")
    service = ResearchService(repo, repo.load_docs(), sparse_settings())

    summary = asyncio.run(service.import_ready_chunks(jsonl))

    assert summary.chunks == 2
    manifest = repo.load_manifest()
    assert set(manifest) == {"indexador:d1", "indexador:d2"}
    assert manifest["indexador:d1"].filename == "artigo_silva.pdf"
    assert manifest["indexador:d1"].docname == "artigo_silva"
    assert len(repo.load_docs().texts) == 2


def test_servico_mantem_acervo_se_importacao_falhar(tmp_path):
    jsonl = tmp_path / "a.jsonl"
    jsonl.write_text(sink_row("c1", "t") + "\n")
    repo = LibraryRepository(tmp_path / "acervo", tmp_path / "docs", paperqa.Docs)
    docs = repo.load_docs()

    async def broken(work, documents, settings):
        work.texts.append("lixo")
        raise RuntimeError("embedding falhou")

    service = ResearchService(repo, docs, sparse_settings(), ready_importer=broken)
    with pytest.raises(RuntimeError):
        asyncio.run(service.import_ready_chunks(jsonl))
    assert service.docs.texts == [] and not repo.manifest_path.exists()


def test_servico_arquivo_ausente(tmp_path):
    repo = LibraryRepository(tmp_path / "acervo", tmp_path / "docs", paperqa.Docs)
    service = ResearchService(repo, repo.load_docs(), sparse_settings())
    with pytest.raises(ReadyChunksError, match="não encontrado"):
        asyncio.run(service.import_ready_chunks(tmp_path / "nao_existe.jsonl"))


# --- PAD-03: imagens do trecho citado -----------------------------------------
def _ctx(cid, name, **images):
    return SimpleNamespace(id=cid, text=SimpleNamespace(name=name, text=name, chunk_id=cid, **images))


def test_mostra_so_imagens_dos_trechos_citados(tmp_path):
    fig = tmp_path / "fig.png"
    fig.write_bytes(b"png")
    formula = tmp_path / "f.png"
    formula.write_bytes(b"png")
    session = SimpleNamespace(
        raw_answer="Conforme (pqac-aaaaaaaa).",
        contexts=[
            _ctx(
                "pqac-aaaaaaaa", "Silva pages 3",
                figure_files=(str(fig),), formula_image_files=(str(formula), None),
            ),
            _ctx("pqac-bbbbbbbb", "Souza pages 1", figure_files=(str(fig),)),
        ],
    )
    groups = cited_images([session])
    assert [g.title for g in groups] == ["Silva pages 3"]
    kinds = [(i.path.name, i.kind) for i in groups[0].images]
    assert kinds == [("fig.png", "Figura/tabela"), ("f.png", "Fórmula")]


def test_sem_chave_de_citacao_usa_todos_os_trechos():
    session = SimpleNamespace(raw_answer="sem chaves", contexts=[_ctx("a", "x"), _ctx("b", "y")])
    assert len(cited_contexts(session)) == 2


def test_imagem_que_sumiu_do_disco_e_avisada():
    text = SimpleNamespace(name="t", image_files=("/nao/existe.png",))
    group = images_of_text(text, exists=lambda p: False)
    assert group.images == () and group.missing == ("/nao/existe.png",)


def test_imagem_repetida_aparece_uma_vez(tmp_path):
    fig = tmp_path / "fig.png"
    fig.write_bytes(b"png")
    session = SimpleNamespace(
        raw_answer="",
        contexts=[_ctx("a", "t1", figure_files=(str(fig),)), _ctx("b", "t2", image_files=(str(fig),))],
    )
    groups = cited_images([session])
    assert sum(len(g.images) for g in groups) == 1


def test_caminhos_relativos_viram_absolutos_pela_pasta_do_jsonl(tmp_path):
    # Indexador 0.13+: imagens em <coleção>_arquivos/, caminhos relativos ao JSONL.
    pasta = tmp_path / "para_importar"
    figura = pasta / "acervo_arquivos" / "images" / "f.webp"
    figura.parent.mkdir(parents=True)
    figura.write_bytes(b"x")
    antigo = "/pacote/images/p.webp"  # Indexador antigo: absoluto, fica como está
    jsonl = pasta / "acervo.jsonl"
    jsonl.write_text(
        sink_row("c1", "texto", figure_files=["acervo_arquivos/images/f.webp"], image_files=[antigo]) + "\n",
        encoding="utf-8",
    )
    chunk = read_jsonl(jsonl)[0]
    assert chunk.figure_files == (str(figura.resolve()),)
    assert chunk.image_files == (antigo,)
    shown = images_of_text(SimpleNamespace(name="t", figure_files=chunk.figure_files))
    assert shown.images[0].path == figura.resolve()
