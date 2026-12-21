"""Adaptação de currículo para uma vaga (sem inventar conteúdo)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from src.avaliar import AvaliacaoVaga
from src.fontes import Vaga
from src.llm import chamar_llm

logger = logging.getLogger(__name__)

PROMPT_SISTEMA_ADAPTACAO: str = (
    "Você é um especialista em currículos. "
    "Adapte o currículo para a vaga SEM inventar informações."
)

PROMPT_ADAPTACAO_TEMPLATE: str = """
Adapte o currículo base para a vaga abaixo.

REGRAS OBRIGATÓRIAS (muito importante):
- Use SOMENTE informações que já existem no currículo base.
- É PROIBIDO adicionar experiência, tecnologia, empresa, número, resultado, certificação, projeto, idioma ou qualquer fato que não esteja no currículo base.
- Você pode reordenar, reescrever e destacar conteúdos existentes para aumentar a aderência à vaga.
- Se algo importante da vaga não existir no currículo base, NÃO invente; apenas omita ou deixe claro que não consta (sem criar fatos).
- Gere o currículo no mesmo idioma da vaga (detecte pelo título/descrição).
- Responda SOMENTE com o currículo adaptado em Markdown, sem comentários extras.

CURRÍCULO BASE (fonte única de verdade):
{curriculo_base}

VAGA:
Título: {titulo}
Empresa: {empresa}
Idioma/Local: {local}
URL: {url}
Descrição:
{descricao}

AVALIAÇÃO (resumo):
Nota: {nota}
Atende: {atende}
Falta: {falta}
Motivo: {motivo}
""".strip()

PROMPT_SISTEMA_CHECAGEM: str = (
    "Você é um auditor rigoroso. "
    "Compare textos e responda APENAS com JSON válido, sem markdown."
)

PROMPT_CHECAGEM_TEMPLATE: str = """
Verifique se o currículo adaptado contém alguma afirmação que NÃO tenha base no currículo original.

Responda SOMENTE com JSON válido, sem markdown, no formato:
{{
  "tem_inconsistencias": <true ou false>,
  "afirmacoes_sem_base": ["afirmação do currículo adaptado que não aparece no original"]
}}

Regras:
- Liste apenas afirmações concretas sem base no original (tecnologia, empresa, experiência, número, resultado, certificação, projeto, idioma etc.).
- Se estiver tudo ok, retorne tem_inconsistencias=false e lista vazia.
- Não seja excessivamente literal: reformulações são aceitáveis se o fato existir no original.

CURRÍCULO ORIGINAL:
{curriculo_base}

CURRÍCULO ADAPTADO:
{curriculo_adaptado}
""".strip()

PROMPT_REPARO_JSON_CHECAGEM: str = """
A resposta anterior não era JSON válido no formato exigido.
Converta/corrija para SOMENTE JSON válido, sem markdown:
{{"tem_inconsistencias": true/false, "afirmacoes_sem_base": ["..."]}}

Resposta anterior:
{resposta_anterior}
""".strip()


class ResultadoAdaptacao(dict[str, Any]):
    """Resultado da adaptação de currículo."""


def _extrair_json_objeto(texto: str) -> dict[str, Any]:
    texto_limpo = texto.strip()
    if not texto_limpo:
        raise ValueError("Resposta vazia.")

    try:
        dados = json.loads(texto_limpo)
        if isinstance(dados, dict):
            return dados
    except json.JSONDecodeError:
        pass

    bloco = re.search(
        r"```(?:json)?\s*(\{.*?\})\s*```", texto_limpo, flags=re.DOTALL | re.IGNORECASE
    )
    if bloco:
        dados = json.loads(bloco.group(1))
        if isinstance(dados, dict):
            return dados

    inicio = texto_limpo.find("{")
    fim = texto_limpo.rfind("}")
    if inicio != -1 and fim != -1 and fim > inicio:
        dados = json.loads(texto_limpo[inicio : fim + 1])
        if isinstance(dados, dict):
            return dados

    raise ValueError("Não foi possível extrair JSON da resposta.")


def _validar_resultado_checagem(dados: dict[str, Any]) -> dict[str, Any]:
    campos = {"tem_inconsistencias", "afirmacoes_sem_base"}
    faltando = campos - set(dados.keys())
    if faltando:
        raise ValueError(f"JSON sem campos obrigatórios: {sorted(faltando)}")

    tem_inconsistencias = dados["tem_inconsistencias"]
    if not isinstance(tem_inconsistencias, bool):
        raise TypeError("Campo 'tem_inconsistencias' deve ser booleano.")

    afirmacoes = dados["afirmacoes_sem_base"]
    if not isinstance(afirmacoes, list) or not all(
        isinstance(x, str) for x in afirmacoes
    ):
        raise TypeError("Campo 'afirmacoes_sem_base' deve ser lista de strings.")

    afirmacoes_limpas = [a.strip() for a in afirmacoes if a.strip()]
    # Se a lista tem itens, força inconsistência para segurança.
    if afirmacoes_limpas and not tem_inconsistencias:
        tem_inconsistencias = True

    return {
        "tem_inconsistencias": tem_inconsistencias,
        "afirmacoes_sem_base": afirmacoes_limpas,
    }


def _montar_prompt_adaptacao(
    curriculo_base: str, vaga: Vaga, avaliacao: AvaliacaoVaga
) -> str:
    return PROMPT_ADAPTACAO_TEMPLATE.format(
        curriculo_base=curriculo_base,
        titulo=str(vaga.get("titulo", "")),
        empresa=str(vaga.get("empresa", "")),
        local=str(vaga.get("local", "")) or "não informado",
        url=str(vaga.get("url", "")),
        descricao=str(vaga.get("descricao", "")),
        nota=avaliacao.get("nota", ""),
        atende=", ".join(avaliacao.get("atende", [])),
        falta=", ".join(avaliacao.get("falta", [])),
        motivo=str(avaliacao.get("motivo", "")),
    )


def _montar_prompt_checagem(curriculo_base: str, curriculo_adaptado: str) -> str:
    return PROMPT_CHECAGEM_TEMPLATE.format(
        curriculo_base=curriculo_base,
        curriculo_adaptado=curriculo_adaptado,
    )


def _pode_chamar(
    contador_chamadas: dict[str, int] | None, max_chamadas: int | None
) -> bool:
    if contador_chamadas is None or max_chamadas is None:
        return True
    return contador_chamadas.get("total", 0) < max_chamadas


def _registrar_chamada(contador_chamadas: dict[str, int] | None) -> None:
    if contador_chamadas is not None:
        contador_chamadas["total"] = contador_chamadas.get("total", 0) + 1


def checar_inconsistencias(
    curriculo_base: str,
    curriculo_adaptado: str,
    *,
    contador_chamadas: dict[str, int] | None = None,
    max_chamadas: int | None = None,
    modelo: str | None = None,
) -> dict[str, Any] | None:
    """Pede ao LLM para identificar afirmações sem base no currículo original."""
    if not _pode_chamar(contador_chamadas, max_chamadas):
        logger.warning(
            "Limite de chamadas LLM atingido antes da checagem anti-invenção."
        )
        return None

    prompt = _montar_prompt_checagem(curriculo_base, curriculo_adaptado)
    try:
        _registrar_chamada(contador_chamadas)
        resposta = chamar_llm(prompt, system=PROMPT_SISTEMA_CHECAGEM, modelo=modelo)
    except (RuntimeError, ValueError) as exc:
        logger.error("Erro na checagem anti-invenção: %s", exc)
        return None

    try:
        return _validar_resultado_checagem(_extrair_json_objeto(resposta))
    except (ValueError, json.JSONDecodeError, TypeError) as exc:
        logger.warning(
            "JSON inválido na checagem anti-invenção (%s). Tentando reparar.", exc
        )

    if not _pode_chamar(contador_chamadas, max_chamadas):
        logger.warning("Limite de chamadas LLM atingido no reparo da checagem.")
        return None

    try:
        _registrar_chamada(contador_chamadas)
        resposta_reparo = chamar_llm(
            PROMPT_REPARO_JSON_CHECAGEM.format(resposta_anterior=resposta),
            system=PROMPT_SISTEMA_CHECAGEM,
            modelo=modelo,
        )
        return _validar_resultado_checagem(_extrair_json_objeto(resposta_reparo))
    except (RuntimeError, ValueError, json.JSONDecodeError, TypeError) as exc:
        logger.error("Falha na checagem anti-invenção após retry: %s", exc)
        return None


def adaptar_curriculo(
    vaga: Vaga,
    curriculo_base: str,
    avaliacao: AvaliacaoVaga,
    *,
    contador_chamadas: dict[str, int] | None = None,
    max_chamadas: int | None = None,
    modelo: str | None = None,
) -> ResultadoAdaptacao | None:
    """Gera currículo adaptado e roda checagem anti-invenção."""
    if not curriculo_base or not curriculo_base.strip():
        logger.error("Currículo base vazio; adaptação cancelada.")
        return None

    if not _pode_chamar(contador_chamadas, max_chamadas):
        logger.warning(
            "Limite de chamadas LLM atingido antes da adaptação da vaga '%s'.",
            vaga.get("titulo", ""),
        )
        return None

    prompt = _montar_prompt_adaptacao(curriculo_base, vaga, avaliacao)
    try:
        _registrar_chamada(contador_chamadas)
        curriculo_adaptado = chamar_llm(
            prompt, system=PROMPT_SISTEMA_ADAPTACAO, modelo=modelo
        )
    except (RuntimeError, ValueError) as exc:
        logger.error(
            "Erro ao adaptar currículo para '%s': %s", vaga.get("titulo", ""), exc
        )
        return None

    if not curriculo_adaptado.strip():
        logger.error(
            "LLM retornou currículo adaptado vazio para '%s'.", vaga.get("titulo", "")
        )
        return None

    checagem = checar_inconsistencias(
        curriculo_base,
        curriculo_adaptado,
        contador_chamadas=contador_chamadas,
        max_chamadas=max_chamadas,
        modelo=modelo,
    )

    revisar_manualmente = False
    afirmacoes_sem_base: list[str] = []
    status_checagem = "ok"

    if checagem is None:
        revisar_manualmente = True
        status_checagem = "checagem_indisponivel"
        logger.warning(
            "Checagem anti-invenção indisponível para '%s'; marcar para revisão manual.",
            vaga.get("titulo", ""),
        )
    else:
        afirmacoes_sem_base = checagem["afirmacoes_sem_base"]
        if checagem["tem_inconsistencias"] and afirmacoes_sem_base:
            revisar_manualmente = True
            status_checagem = "inconsistencias_encontradas"
            logger.warning(
                "Inconsistências detectadas na adaptação de '%s': %s",
                vaga.get("titulo", ""),
                afirmacoes_sem_base,
            )
        elif checagem["tem_inconsistencias"] and not afirmacoes_sem_base:
            # Resposta ambígua: por segurança, pede revisão.
            revisar_manualmente = True
            status_checagem = "checagem_ambigua"

    return ResultadoAdaptacao(
        {
            "curriculo_adaptado": curriculo_adaptado.strip(),
            "revisar_manualmente": revisar_manualmente,
            "afirmacoes_sem_base": afirmacoes_sem_base,
            "status_checagem": status_checagem,
        }
    )
