"""Módulo central de acesso ao LLM.

Nenhum outro módulo do projeto deve chamar o provedor de LLM diretamente.
A troca de provedor/modelo é feita por variáveis de ambiente e pelo parâmetro
opcional ``modelo`` de ``chamar_llm``.
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from litellm import completion
from openai import OpenAIError

logger = logging.getLogger(__name__)

PROMPT_SISTEMA_PADRAO: str = (
    "Você é um assistente útil e objetivo. Responda de forma clara e honesta."
)


def _obter_configuracao_llm(modelo_override: str | None = None) -> tuple[str, str]:
    """Lê e valida as configurações do LLM a partir do ambiente."""
    load_dotenv()
    modelo_env = os.getenv("LLM_MODEL", "").strip()
    modelo = (modelo_override or "").strip() or modelo_env
    chave_api = os.getenv("LLM_API_KEY", "").strip()

    if not modelo:
        raise ValueError(
            "Modelo LLM não configurado. Defina LLM_MODEL (ou o modelo específico da etapa) no .env."
        )
    if not chave_api:
        raise ValueError("LLM_API_KEY não configurado. Defina no .env ou no ambiente.")

    return modelo, chave_api


def chamar_llm(
    prompt: str,
    system: str | None = None,
    modelo: str | None = None,
) -> str:
    """Chama o LLM configurado e retorna o texto da resposta.

    Args:
        prompt: Conteúdo da mensagem do usuário.
        system: Mensagem de sistema opcional. Usa um padrão quando ausente.
        modelo: Nome do modelo a usar. Quando ausente, usa LLM_MODEL do ambiente.

    Returns:
        Texto da resposta do modelo.

    Raises:
        ValueError: Se configuração obrigatória estiver ausente ou resposta vazia.
        RuntimeError: Se a chamada ao provedor falhar.
    """
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("O prompt deve ser uma string não vazia.")

    modelo_resolvido, chave_api = _obter_configuracao_llm(modelo)
    mensagem_sistema = system if (system and system.strip()) else PROMPT_SISTEMA_PADRAO
    mensagens = [
        {"role": "system", "content": mensagem_sistema},
        {"role": "user", "content": prompt},
    ]

    logger.info("Chamando LLM (modelo configurado: %s)", modelo_resolvido)
    try:
        resposta = completion(
            model=modelo_resolvido, messages=mensagens, api_key=chave_api
        )
    except OpenAIError as exc:
        logger.error("Falha na chamada ao LLM: %s", exc)
        raise RuntimeError("Falha ao chamar o provedor de LLM.") from exc

    try:
        conteudo = resposta.choices[0].message.content
    except (AttributeError, IndexError, KeyError, TypeError) as exc:
        logger.error("Resposta do LLM em formato inesperado: %s", exc)
        raise RuntimeError("Resposta do LLM em formato inesperado.") from exc

    if not isinstance(conteudo, str) or not conteudo.strip():
        raise ValueError("O LLM retornou uma resposta vazia.")

    return conteudo
