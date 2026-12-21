"""Exportação de currículos adaptados (.docx), relatório (.md/.csv) e resumo de efetividade."""

from __future__ import annotations

import csv
import logging
import re
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from docx import Document

from src.fontes import Vaga

logger = logging.getLogger(__name__)


def _remover_acentos(texto: str) -> str:
    normalizado = unicodedata.normalize("NFKD", texto)
    return "".join(ch for ch in normalizado if not unicodedata.combining(ch))


def sanitizar_nome_arquivo(texto: str, *, max_len: int = 80) -> str:
    """Remove caracteres especiais e normaliza para uso em nome de arquivo."""
    sem_acentos = _remover_acentos(texto or "")
    sem_especiais = re.sub(r"[^A-Za-z0-9 _-]+", " ", sem_acentos)
    normalizado = re.sub(r"[\s_-]+", "_", sem_especiais).strip("_.")
    if not normalizado:
        normalizado = "arquivo"
    return normalizado[:max_len].rstrip("_.") or "arquivo"


def _data_para_nome(vaga: Vaga) -> str:
    data = str(vaga.get("data", "") or "").strip()
    if data:
        # Tenta pegar YYYY-MM-DD do início
        match = re.match(r"(\d{4}-\d{2}-\d{2})", data)
        if match:
            return match.group(1)
        try:
            dt = datetime.fromisoformat(data)
            return dt.date().isoformat()
        except ValueError:
            pass
    return datetime.now(UTC).date().isoformat()


def nome_arquivo_curriculo(vaga: Vaga) -> str:
    empresa = sanitizar_nome_arquivo(str(vaga.get("empresa", "") or "empresa"))
    cargo = sanitizar_nome_arquivo(str(vaga.get("titulo", "") or "vaga"))
    data = _data_para_nome(vaga)
    return f"{empresa}_{cargo}_{data}.docx"


def _adicionar_markdown_simples(documento: Document, texto: str) -> None:
    for linha in texto.splitlines():
        stripped = linha.strip()
        if not stripped:
            documento.add_paragraph("")
            continue
        if stripped.startswith("# "):
            documento.add_heading(stripped[2:].strip(), level=1)
            continue
        if stripped.startswith("## "):
            documento.add_heading(stripped[3:].strip(), level=2)
            continue
        if stripped.startswith("### "):
            documento.add_heading(stripped[4:].strip(), level=3)
            continue
        if stripped.startswith(("- ", "* ")):
            documento.add_paragraph(stripped[2:].strip(), style="List Bullet")
            continue

        # numeração simples "1. "
        match_num = re.match(r"\d+\.\s+(.*)", stripped)
        if match_num:
            documento.add_paragraph(match_num.group(1).strip(), style="List Number")
            continue

        documento.add_paragraph(stripped)


def exportar_curriculo_docx(
    vaga: Vaga,
    curriculo_adaptado: str,
    diretorio_saida: str | Path,
) -> Path:
    """Gera um arquivo .docx para a vaga e retorna o caminho salvo."""
    saida = Path(diretorio_saida)
    saida.mkdir(parents=True, exist_ok=True)

    nome = nome_arquivo_curriculo(vaga)
    caminho = saida / nome

    documento = Document()
    titulo = str(vaga.get("titulo", "") or "Currículo Adaptado").strip()
    empresa = str(vaga.get("empresa", "") or "").strip()
    cabecalho = titulo if not empresa else f"{titulo} - {empresa}"
    documento.add_heading(cabecalho, level=0)
    documento.add_paragraph(f"Vaga: {vaga.get('url', '')}")
    documento.add_paragraph("")

    _adicionar_markdown_simples(documento, curriculo_adaptado)

    documento.save(str(caminho))
    logger.info("Currículo exportado: %s", caminho)
    return caminho


def _escapar_md(texto: str) -> str:
    return (texto or "").replace("|", "\\|").replace("\n", " ").strip()


def _nota_para_ordenacao(valor: Any) -> float:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return -1.0


def _normalizar_item(item: dict[str, Any]) -> dict[str, Any]:
    """Garante colunas estáveis para exportação tabular (Excel/Power BI)."""
    nota = item.get("nota", "")
    try:
        nota_num: float | str = float(nota)
    except (TypeError, ValueError):
        nota_num = ""
    nota_minima = item.get("nota_minima", "")
    try:
        nota_minima_num: float | str = float(nota_minima)
    except (TypeError, ValueError):
        nota_minima_num = ""
    match_ok = ""
    if isinstance(nota_num, float) and isinstance(nota_minima_num, float):
        match_ok = 1 if nota_num >= nota_minima_num else 0
    return {
        "data_execucao": str(item.get("data_execucao", "") or ""),
        "fonte": str(item.get("fonte", "") or ""),
        "empresa": str(item.get("empresa", "") or ""),
        "titulo": str(item.get("titulo", "") or ""),
        "url": str(item.get("url", "") or ""),
        "nota": nota_num,
        "nota_minima": nota_minima_num,
        "match_minimo": match_ok,
        "status": str(item.get("status", "") or ""),
        "motivo": str(item.get("motivo", "") or ""),
    }


def gerar_relatorio_md(
    resultados: list[dict[str, Any]], caminho_saida: str | Path
) -> Path:
    """Gera relatório Markdown ordenado por nota (desc)."""
    caminho = Path(caminho_saida)
    caminho.parent.mkdir(parents=True, exist_ok=True)

    ordenados = sorted(
        resultados,
        key=lambda r: _nota_para_ordenacao(r.get("nota", 0)),
        reverse=True,
    )

    linhas = [
        "# Relatório de vagas",
        "",
        f"Total: {len(ordenados)}",
        "",
        "| Nota | Empresa | Cargo | Link | Status | Motivo |",
        "| ---: | --- | --- | --- | --- | --- |",
    ]

    for item in ordenados:
        nota = item.get("nota", "")
        empresa = _escapar_md(str(item.get("empresa", "")))
        cargo = _escapar_md(str(item.get("titulo", "")))
        link = _escapar_md(str(item.get("url", "")))
        status = _escapar_md(str(item.get("status", "")))
        motivo = _escapar_md(str(item.get("motivo", "")))
        linhas.append(
            f"| {nota} | {empresa} | {cargo} | {link} | {status} | {motivo} |"
        )

    with open(caminho, "w", encoding="utf-8") as arquivo:
        arquivo.write("\n".join(linhas) + "\n")
    logger.info("Relatório gerado: %s", caminho)
    return caminho


def gerar_relatorio_csv(
    resultados: list[dict[str, Any]], caminho_saida: str | Path
) -> Path:
    """Gera relatório CSV (UTF-8 com BOM) pronto para Excel/Power BI."""
    caminho = Path(caminho_saida)
    caminho.parent.mkdir(parents=True, exist_ok=True)

    ordenados = sorted(
        resultados,
        key=lambda r: _nota_para_ordenacao(r.get("nota", 0)),
        reverse=True,
    )
    linhas = [_normalizar_item(r) for r in ordenados]
    campos = [
        "data_execucao",
        "fonte",
        "empresa",
        "titulo",
        "url",
        "nota",
        "nota_minima",
        "match_minimo",
        "status",
        "motivo",
    ]

    with open(caminho, "w", encoding="utf-8-sig", newline="") as arquivo:
        writer = csv.DictWriter(arquivo, fieldnames=campos, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for linha in linhas:
            writer.writerow(linha)

    logger.info("Relatório CSV gerado: %s", caminho)
    return caminho


def _pct(parte: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((parte / total) * 100, 2)


def calcular_resumo_efetividade(
    resultados: list[dict[str, Any]], *, nota_minima: float
) -> dict[str, Any]:
    """Calcula métricas de efetividade (match >= nota_minima)."""
    total = len(resultados)
    avaliadas = [r for r in resultados if isinstance(r.get("nota"), (int, float))]
    erros = [r for r in resultados if str(r.get("status", "")).startswith("erro_")]
    dry_run = [r for r in resultados if r.get("status") == "dry-run"]
    match = [r for r in avaliadas if float(r["nota"]) >= float(nota_minima)]
    abaixo = [r for r in avaliadas if float(r["nota"]) < float(nota_minima)]
    adaptadas = [r for r in resultados if str(r.get("status", "")).startswith("adaptada")]
    return {
        "nota_minima": float(nota_minima),
        "total_vagas": total,
        "vagas_dry_run": len(dry_run),
        "vagas_avaliadas": len(avaliadas),
        "vagas_match_minimo": len(match),
        "vagas_abaixo_minimo": len(abaixo),
        "vagas_adaptadas": len(adaptadas),
        "vagas_com_erro": len(erros),
        "taxa_avaliacao_pct": _pct(len(avaliadas), total),
        "efetividade_match_pct": _pct(len(match), len(avaliadas)),
        "taxa_adaptacao_sobre_match_pct": _pct(len(adaptadas), len(match)),
        "taxa_erro_pct": _pct(len(erros), total),
    }


def gerar_resumo_efetividade(
    resultados: list[dict[str, Any]],
    caminho_saida: str | Path,
    *,
    nota_minima: float,
) -> Path:
    """Gera um CSV de resumo (uma linha) com efetividade em % para Power BI/Excel."""
    caminho = Path(caminho_saida)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    resumo = calcular_resumo_efetividade(resultados, nota_minima=nota_minima)
    resumo["data_execucao"] = datetime.now(UTC).isoformat()

    campos = list(resumo.keys())
    # Acrescenta/atualiza em modo append para manter histórico (série temporal no BI)
    escrever_header = not caminho.exists() or caminho.stat().st_size == 0
    with open(caminho, "a", encoding="utf-8-sig", newline="") as arquivo:
        writer = csv.DictWriter(arquivo, fieldnames=campos, delimiter=";")
        if escrever_header:
            writer.writeheader()
        writer.writerow(resumo)

    logger.info("Resumo de efetividade gerado: %s", caminho)
    return caminho
