"""CLI do agente de vagas."""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests
import yaml
from dotenv import load_dotenv

from src.adaptar import adaptar_curriculo
from src.avaliar import (
    avaliar_vaga,
    carregar_vagas_vistas,
    filtrar_vagas_novas,
    marcar_vaga_vista,
    pre_filtrar_vagas,
    salvar_vagas_vistas,
)
from src.exportar import (
    exportar_curriculo_docx,
    gerar_relatorio_csv,
    gerar_relatorio_md,
    gerar_resumo_efetividade,
)
from src.fontes import (
    buscar_greenhouse,
    buscar_himalayas,
    buscar_lever,
    buscar_remoteok,
    buscar_remotive,
    buscar_wwr_rss,
)

logger = logging.getLogger(__name__)

CAMINHO_CONFIG_PADRAO = Path("config.yaml")
CAMINHO_CURRICULO_PADRAO = Path("data/curriculo_base.md")
CAMINHO_VISTAS_PADRAO = Path("data/vagas_vistas.json")
DIR_SAIDA_PADRAO = Path("output")
DIR_LOGS_PADRAO = Path("logs")


def carregar_config(caminho: Path) -> dict[str, Any]:
    """Carrega o arquivo YAML de configuração."""
    with open(caminho, "r", encoding="utf-8") as arquivo:
        dados = yaml.safe_load(arquivo) or {}
    if not isinstance(dados, dict):
        raise TypeError("config.yaml deve conter um objeto YAML (mapeamento).")
    return dados


def carregar_curriculo(caminho: Path) -> str:
    """Lê o currículo base em texto/Markdown."""
    with open(caminho, "r", encoding="utf-8") as arquivo:
        return arquivo.read()


def resolver_modelos() -> tuple[str | None, str | None]:
    """Resolve os modelos de avaliação e adaptação a partir do ambiente."""
    load_dotenv()
    fallback = os.getenv("LLM_MODEL", "").strip() or None
    avaliacao = os.getenv("LLM_MODEL_AVALIACAO", "").strip() or fallback
    adaptacao = os.getenv("LLM_MODEL_ADAPTACAO", "").strip() or fallback
    return avaliacao, adaptacao


def configurar_logging(
    nivel: str = "INFO", diretorio_logs: Path = DIR_LOGS_PADRAO
) -> Path:
    """Configura logging em arquivo e no console. Retorna o caminho do log."""
    diretorio_logs.mkdir(parents=True, exist_ok=True)
    nome = datetime.now(UTC).strftime("execucao_%Y%m%d_%H%M%S.log")
    caminho_log = diretorio_logs / nome

    logger_raiz = logging.getLogger()
    logger_raiz.setLevel(getattr(logging, nivel.upper(), logging.INFO))
    logger_raiz.handlers.clear()

    formato = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    handler_arquivo = logging.FileHandler(caminho_log, encoding="utf-8")
    handler_arquivo.setFormatter(formato)
    logger_raiz.addHandler(handler_arquivo)

    handler_console = logging.StreamHandler()
    handler_console.setFormatter(formato)
    logger_raiz.addHandler(handler_console)

    return caminho_log


def _coletar_boards(
    config: dict[str, Any],
    chave: str,
    campo_token: str,
    buscar: Callable[..., list[Any]],
    intervalo: float,
) -> list[Any]:
    """Coleta vagas de boards listados no config (Greenhouse/Lever)."""
    boards = config.get(chave, [])
    vagas: list[Any] = []
    if not isinstance(boards, list):
        logger.error("config.yaml: '%s' deve ser uma lista; ignorando.", chave)
        return vagas

    for board in boards:
        if not isinstance(board, dict):
            logger.warning("Board de '%s' ignorado (formato inválido).", chave)
            continue
        identificador = str(board.get(campo_token, "")).strip()
        nome = str(board.get("name", "")).strip()
        if not identificador:
            logger.warning(
                "Board de '%s' sem '%s' ignorado (nome=%s).",
                chave,
                campo_token,
                nome,
            )
            continue
        try:
            vagas.extend(
                buscar(
                    identificador,
                    nome=nome or None,
                    intervalo_segundos=intervalo,
                )
            )
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.error(
                "Falha ao coletar '%s' (%s): %s", chave, nome or identificador, exc
            )
    return vagas


def _coletar_vagas(config: dict[str, Any]) -> list[Any]:
    """Coleta vagas das fontes habilitadas (Remotive, RemoteOK, Himalayas, Greenhouse, Lever e WWR)."""
    intervalo = float(config.get("intervalo_minimo_entre_chamadas_segundos", 2))
    vagas: list[Any] = []

    try:
        vagas.extend(buscar_remotive(intervalo_segundos=intervalo))
    except (requests.RequestException, ValueError, TypeError) as exc:
        logger.error("Falha ao coletar Remotive: %s", exc)

    try:
        vagas.extend(buscar_remoteok(intervalo_segundos=intervalo))
    except (requests.RequestException, ValueError, TypeError) as exc:
        logger.error("Falha ao coletar RemoteOK: %s", exc)

    try:
        vagas.extend(buscar_himalayas(intervalo_segundos=intervalo))
    except (requests.RequestException, ValueError, TypeError) as exc:
        logger.error("Falha ao coletar Himalayas: %s", exc)

    vagas.extend(
        _coletar_boards(
            config, "boards_greenhouse", "token", buscar_greenhouse, intervalo
        )
    )
    vagas.extend(
        _coletar_boards(
            config, "boards_lever", "company", buscar_lever, intervalo
        )
    )

    try:
        vagas.extend(buscar_wwr_rss(intervalo_segundos=intervalo))
    except (requests.RequestException, ValueError, TypeError) as exc:
        logger.error("Falha ao coletar We Work Remotely: %s", exc)

    return vagas


def montar_parser() -> argparse.ArgumentParser:
    """Cria o parser de argumentos da CLI."""
    parser = argparse.ArgumentParser(
        description="Busca vagas, avalia aderência e gera currículos adaptados."
    )
    parser.add_argument(
        "--max-vagas",
        type=int,
        default=None,
        help="Máximo de vagas a avaliar após o pré-filtro.",
    )
    parser.add_argument(
        "--nota-minima",
        type=float,
        default=None,
        help="Nota mínima para adaptar currículo (0-10).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Não chama LLM e não gera .docx; apenas coleta e filtra.",
    )
    parser.add_argument(
        "--config",
        default=str(CAMINHO_CONFIG_PADRAO),
        help="Caminho do config.yaml.",
    )
    parser.add_argument(
        "--curriculo",
        default=str(CAMINHO_CURRICULO_PADRAO),
        help="Caminho do currículo base.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Nível de log (DEBUG, INFO, WARNING, ERROR).",
    )
    return parser


def executar(args: argparse.Namespace) -> int:
    """Executa o fluxo principal do agente."""
    caminho_log = configurar_logging(args.log_level)
    data_execucao = datetime.now(UTC).isoformat()
    logger.info("Log da execução: %s", caminho_log)

    config = carregar_config(Path(args.config))
    curriculo = carregar_curriculo(Path(args.curriculo))
    modelo_avaliacao, modelo_adaptacao = resolver_modelos()
    logger.info(
        "Modelos LLM: avaliacao=%s | adaptacao=%s",
        modelo_avaliacao or "padrao",
        modelo_adaptacao or "padrao",
    )
    if not curriculo.strip():
        logger.error("Currículo base vazio: %s", args.curriculo)
        print("Erro: currículo base vazio. Preencha data/curriculo_base.md.")
        return 1

    nota_minima = (
        float(args.nota_minima)
        if args.nota_minima is not None
        else float(config.get("nota_minima", 7.0))
    )
    max_chamadas = int(config.get("max_chamadas_llm_por_execucao", 30))
    palavras_chave = config.get("palavras_chave", [])
    if not isinstance(palavras_chave, list):
        raise TypeError("config.yaml: 'palavras_chave' deve ser uma lista.")
    niveis = config.get("nivel", [])
    if not isinstance(niveis, list):
        raise TypeError("config.yaml: 'nivel' deve ser uma lista.")

    vagas = _coletar_vagas(config)
    logger.info("Vagas coletadas (total bruto): %s", len(vagas))

    vistas = carregar_vagas_vistas(str(CAMINHO_VISTAS_PADRAO))
    vagas_novas = filtrar_vagas_novas(vagas, vistas)
    logger.info("Vagas novas após deduplicação: %s", len(vagas_novas))

    vagas_filtradas = pre_filtrar_vagas(
        vagas_novas,
        [str(p) for p in palavras_chave],
        [str(n) for n in niveis],
    )
    if args.max_vagas is not None:
        vagas_filtradas = vagas_filtradas[: max(args.max_vagas, 0)]
        logger.info("Limitando a %s vagas por --max-vagas", len(vagas_filtradas))

    resultados_relatorio: list[dict[str, Any]] = []
    contador_chamadas = {"total": 0}
    avaliadas = 0
    adaptadas = 0

    for vaga in vagas_filtradas:
        vaga_id = str(vaga.get("id", ""))

        if args.dry_run:
            resultados_relatorio.append(
                {
                    "data_execucao": data_execucao,
                    "fonte": vaga.get("fonte", ""),
                    "nota": "",
                    "nota_minima": nota_minima,
                    "empresa": vaga.get("empresa", ""),
                    "titulo": vaga.get("titulo", ""),
                    "url": vaga.get("url", ""),
                    "status": "dry-run",
                    "motivo": "Coletada e passou no pré-filtro (sem avaliação LLM).",
                }
            )
            continue

        marcar_vaga_vista(vistas, vaga_id)

        avaliacao = avaliar_vaga(
            vaga,
            curriculo,
            contador_chamadas=contador_chamadas,
            max_chamadas=max_chamadas,
            modelo=modelo_avaliacao,
        )
        if avaliacao is None:
            resultados_relatorio.append(
                {
                    "data_execucao": data_execucao,
                    "fonte": vaga.get("fonte", ""),
                    "nota": "",
                    "nota_minima": nota_minima,
                    "empresa": vaga.get("empresa", ""),
                    "titulo": vaga.get("titulo", ""),
                    "url": vaga.get("url", ""),
                    "status": "erro_avaliacao",
                    "motivo": "Falha na avaliação (LLM/JSON/limite). Ver logs.",
                }
            )
            continue

        avaliadas += 1
        nota = float(avaliacao.get("nota", 0))
        status = "avaliada"
        motivo = str(avaliacao.get("motivo", ""))

        if nota >= nota_minima:
            resultado_adaptacao = adaptar_curriculo(
                vaga,
                curriculo,
                avaliacao,
                contador_chamadas=contador_chamadas,
                max_chamadas=max_chamadas,
                modelo=modelo_adaptacao,
            )
            if resultado_adaptacao is None:
                status = "erro_adaptacao"
            else:
                caminho_docx = exportar_curriculo_docx(
                    vaga, resultado_adaptacao["curriculo_adaptado"], DIR_SAIDA_PADRAO
                )
                adaptadas += 1
                if resultado_adaptacao.get("revisar_manualmente"):
                    status = f"adaptada_revisar_manual ({caminho_docx.name})"
                    afirmacoes = resultado_adaptacao.get("afirmacoes_sem_base", [])
                    motivo = (motivo + " | REVISAR: " + "; ".join(afirmacoes)).strip()
                else:
                    status = f"adaptada ({caminho_docx.name})"
        else:
            status = "abaixo_nota_minima"

        resultados_relatorio.append(
            {
                "data_execucao": data_execucao,
                "fonte": vaga.get("fonte", ""),
                "nota": nota,
                "nota_minima": nota_minima,
                "empresa": vaga.get("empresa", ""),
                "titulo": vaga.get("titulo", ""),
                "url": vaga.get("url", ""),
                "status": status,
                "motivo": motivo,
            }
        )

    if not args.dry_run:
        salvar_vagas_vistas(str(CAMINHO_VISTAS_PADRAO), vistas)
    caminho_relatorio = gerar_relatorio_md(
        resultados_relatorio, DIR_SAIDA_PADRAO / "relatorio.md"
    )
    caminho_csv = gerar_relatorio_csv(
        resultados_relatorio, DIR_SAIDA_PADRAO / "relatorio.csv"
    )
    caminho_resumo = gerar_resumo_efetividade(
        resultados_relatorio,
        DIR_SAIDA_PADRAO / "resumo_efetividade.csv",
        nota_minima=nota_minima,
    )

    resumo = (
        f"Concluido. Coletadas={len(vagas)} | Novas={len(vagas_novas)} | "
        f"Pre-filtradas={len(vagas_filtradas)} | Avaliadas={avaliadas} | "
        f"Adaptadas={adaptadas} | Chamadas_LLM={contador_chamadas['total']} | "
        f"Relatorio={caminho_relatorio} | CSV={caminho_csv} | Resumo={caminho_resumo}"
    )
    logger.info(resumo)
    print(resumo)
    print(f"Log: {caminho_log}")
    if not args.dry_run:
        print(
            "Nenhuma candidatura foi enviada. Revise os arquivos em output/ antes de qualquer ação."
        )
    return 0


def main() -> int:
    """Ponto de entrada da CLI."""
    parser = montar_parser()
    args = parser.parse_args()
    try:
        return executar(args)
    except (OSError, ValueError, RuntimeError, yaml.YAMLError, requests.RequestException) as exc:
        logging.getLogger(__name__).error("Erro fatal: %s", exc)
        print(f"Erro: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())





