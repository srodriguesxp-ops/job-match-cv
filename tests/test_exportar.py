"""Testes do módulo src.exportar."""

from __future__ import annotations

from pathlib import Path

from docx import Document

from src import exportar
from src.fontes import Vaga


def _vaga() -> Vaga:
    return {
        "id": "remotive-1",
        "fonte": "remotive",
        "titulo": "DevOps / SRE (Júnior)",
        "empresa": "Acme & Co.",
        "descricao": "desc",
        "url": "https://exemplo.com/vaga/1",
        "data": "2026-12-14T20:34:41",
    }


def test_sanitizar_nome_arquivo_remove_caracteres_especiais() -> None:
    nome = exportar.sanitizar_nome_arquivo("Acme & Co. / DevOps (Jr)!  ")
    assert nome == "Acme_Co_DevOps_Jr"


def test_nome_arquivo_curriculo_formato() -> None:
    nome = exportar.nome_arquivo_curriculo(_vaga())
    assert nome == "Acme_Co_DevOps_SRE_Junior_2026-12-14.docx"


def test_exportar_curriculo_docx_cria_arquivo(tmp_path: Path) -> None:
    caminho = exportar.exportar_curriculo_docx(
        _vaga(),
        "# Meu CV\n\n## Skills\n- Linux\n- Docker",
        tmp_path,
    )

    assert caminho.exists()
    assert caminho.name == "Acme_Co_DevOps_SRE_Junior_2026-12-14.docx"

    doc = Document(str(caminho))
    textos = [p.text for p in doc.paragraphs]
    assert any("DevOps / SRE (Júnior) - Acme & Co." in t for t in textos)
    assert any("https://exemplo.com/vaga/1" in t for t in textos)
    assert any("Linux" in t for t in textos)
    assert any("Docker" in t for t in textos)


def test_gerar_relatorio_md_ordenado_por_nota(tmp_path: Path) -> None:
    resultados = [
        {
            "nota": 6.5,
            "empresa": "B",
            "titulo": "Job B",
            "url": "https://b",
            "status": "avaliada",
            "motivo": "ok",
        },
        {
            "nota": 9.0,
            "empresa": "A",
            "titulo": "Job A",
            "url": "https://a",
            "status": "adaptada",
            "motivo": "top",
        },
        {
            "nota": 7.0,
            "empresa": "C",
            "titulo": "Job C",
            "url": "https://c",
            "status": "revisar",
            "motivo": "médio",
        },
    ]
    caminho = tmp_path / "relatorio.md"
    retorno = exportar.gerar_relatorio_md(resultados, caminho)

    assert retorno == caminho
    conteudo = caminho.read_text(encoding="utf-8")
    assert "# Relatório de vagas" in conteudo
    assert "| Nota | Empresa | Cargo | Link | Status | Motivo |" in conteudo
    # Ordem por nota desc: 9.0, 7.0, 6.5
    pos_a = conteudo.find("| 9.0 | A | Job A |")
    pos_c = conteudo.find("| 7.0 | C | Job C |")
    pos_b = conteudo.find("| 6.5 | B | Job B |")
    assert pos_a != -1 and pos_c != -1 and pos_b != -1
    assert pos_a < pos_c < pos_b
