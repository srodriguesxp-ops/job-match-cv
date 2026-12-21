"""Avaliação de aderência de vagas ao currículo usando LLM."""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from typing import Any

from src.fontes import Vaga
from src.llm import chamar_llm

logger = logging.getLogger(__name__)

PROMPT_SISTEMA_AVALIACAO: str = (
    "Você é um avaliador técnico de vagas. "
    "Compare o currículo com a vaga e responda APENAS com JSON válido, sem markdown."
)

PROMPT_AVALIACAO_TEMPLATE: str = """
Avalie a aderência do candidato à vaga abaixo.

Responda SOMENTE com um objeto JSON válido, sem texto antes ou depois, no formato exato:
{{
  "nota": <número de 0 a 10>,
  "atende": ["ponto que o candidato atende"],
  "falta": ["requisito que falta ou está fraco"],
  "candidatar": <true ou false>,
  "motivo": "resumo curto em uma frase"
}}

Regras:
- "nota" deve ser número (pode ter decimal).
- "atende" e "falta" devem ser listas de strings curtas.
- "candidatar" deve ser booleano.
- "motivo" deve ser string curta.
- Baseie-se apenas no currículo e na descrição da vaga.

CURRÍCULO:
{curriculo}

VAGA:
Título: {titulo}
Empresa: {empresa}
Fonte: {fonte}
URL: {url}
Descrição:
{descricao}
""".strip()

PROMPT_REPARO_JSON: str = """
A resposta anterior não era um JSON válido no formato exigido.
Converta/corrija para SOMENTE um objeto JSON válido, sem markdown, no formato:
{{"nota": 0-10, "atende": ["..."], "falta": ["..."], "candidatar": true/false, "motivo": "..."}}

Resposta anterior:
{resposta_anterior}
""".strip()


class AvaliacaoVaga(dict[str, Any]):
    """Representa a avaliação normalizada de uma vaga."""


def carregar_vagas_vistas(caminho: str) -> set[str]:
    """Carrega IDs de vagas já processadas."""
    try:
        with open(caminho, "r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
    except FileNotFoundError:
        return set()
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "Não foi possível ler %s (%s). Usando lista vazia.", caminho, exc
        )
        return set()

    if not isinstance(dados, list):
        logger.warning(
            "Formato inválido em %s: esperado lista. Usando lista vazia.", caminho
        )
        return set()

    vistos: set[str] = set()
    for item in dados:
        if isinstance(item, str) and item.strip():
            vistos.add(item.strip())
    return vistos


def salvar_vagas_vistas(caminho: str, ids_vistos: set[str]) -> None:
    """Salva IDs de vagas processadas de forma determinística."""
    lista = sorted(ids_vistos)
    with open(caminho, "w", encoding="utf-8") as arquivo:
        json.dump(lista, arquivo, ensure_ascii=False, indent=2)
        arquivo.write("\n")


def filtrar_vagas_novas(vagas: list[Vaga], ids_vistos: set[str]) -> list[Vaga]:
    """Remove vagas cujo ID já foi visto."""
    novas: list[Vaga] = []
    for vaga in vagas:
        vaga_id = str(vaga.get("id", "")).strip()
        if not vaga_id:
            logger.warning("Vaga sem ID ignorada (fonte=%s).", vaga.get("fonte", ""))
            continue
        if vaga_id in ids_vistos:
            continue
        novas.append(vaga)
    return novas


def marcar_vaga_vista(ids_vistos: set[str], vaga_id: str) -> None:
    """Marca uma vaga como processada."""
    if vaga_id and vaga_id.strip():
        ids_vistos.add(vaga_id.strip())


def _normalizar_texto_busca(texto: str) -> str:
    """Remove acentos e caixa para comparar termos configurados."""
    sem_acentos = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(
        caracter
        for caracter in sem_acentos
        if not unicodedata.combining(caracter)
    )


def _termos_no_texto(termos: list[str], texto: str) -> bool:
    """Verifica se algum termo aparece como palavra inteira no texto."""
    for termo in termos:
        normalizado = _normalizar_texto_busca(termo.strip())
        if not normalizado:
            continue
        padrao = rf"(?<!\w){re.escape(normalizado)}(?!\w)"
        if re.search(padrao, texto):
            return True
    return False


def vaga_passa_pre_filtro(
    vaga: Vaga, palavras_chave: list[str], niveis: list[str] | None = None
) -> bool:
    """Exige área e nível no título, evitando menções genéricas na descrição."""
    titulo = _normalizar_texto_busca(str(vaga.get("titulo", "")))
    if palavras_chave and not _termos_no_texto(palavras_chave, titulo):
        return False
    if not niveis:
        return True
    return _termos_no_texto(niveis, titulo)


def pre_filtrar_vagas(
    vagas: list[Vaga], palavras_chave: list[str], niveis: list[str] | None = None
) -> list[Vaga]:
    """Filtra vagas por área e nível sem usar LLM."""
    selecionadas = [
        vaga
        for vaga in vagas
        if vaga_passa_pre_filtro(vaga, palavras_chave, niveis)
    ]
    logger.info(
        "Pré-filtro: %s de %s vagas selecionadas (palavras-chave=%s, níveis=%s).",
        len(selecionadas),
        len(vagas),
        len(palavras_chave),
        len(niveis or []),
    )
    return selecionadas


def _extrair_json(texto: str) -> dict[str, Any]:
    texto_limpo = texto.strip()
    if not texto_limpo:
        raise ValueError("Resposta vazia.")

    # Tenta JSON direto
    try:
        dados = json.loads(texto_limpo)
        if isinstance(dados, dict):
            return dados
    except json.JSONDecodeError:
        pass

    # Tenta bloco ```json ... ```
    bloco = re.search(
        r"```(?:json)?\s*(\{.*?\})\s*```", texto_limpo, flags=re.DOTALL | re.IGNORECASE
    )
    if bloco:
        dados = json.loads(bloco.group(1))
        if isinstance(dados, dict):
            return dados

    # Tenta do primeiro { ao último }
    inicio = texto_limpo.find("{")
    fim = texto_limpo.rfind("}")
    if inicio != -1 and fim != -1 and fim > inicio:
        dados = json.loads(texto_limpo[inicio : fim + 1])
        if isinstance(dados, dict):
            return dados

    raise ValueError("Não foi possível extrair JSON da resposta.")


def _validar_avaliacao(dados: dict[str, Any]) -> AvaliacaoVaga:
    campos_obrigatorios = {"nota", "atende", "falta", "candidatar", "motivo"}
    faltando = campos_obrigatorios - set(dados.keys())
    if faltando:
        raise ValueError(f"JSON sem campos obrigatórios: {sorted(faltando)}")

    nota_raw = dados["nota"]
    if isinstance(nota_raw, bool) or not isinstance(nota_raw, (int, float)):
        raise TypeError("Campo 'nota' deve ser numérico.")
    nota = float(nota_raw)
    if nota < 0 or nota > 10:
        raise ValueError("Campo 'nota' fora do intervalo 0-10.")

    atende = dados["atende"]
    falta = dados["falta"]
    if not isinstance(atende, list) or not all(isinstance(x, str) for x in atende):
        raise TypeError("Campo 'atende' deve ser lista de strings.")
    if not isinstance(falta, list) or not all(isinstance(x, str) for x in falta):
        raise TypeError("Campo 'falta' deve ser lista de strings.")

    candidatar = dados["candidatar"]
    if not isinstance(candidatar, bool):
        raise TypeError("Campo 'candidatar' deve ser booleano.")

    motivo = dados["motivo"]
    if not isinstance(motivo, str) or not motivo.strip():
        raise ValueError("Campo 'motivo' deve ser string não vazia.")

    return AvaliacaoVaga(
        {
            "nota": nota,
            "atende": atende,
            "falta": falta,
            "candidatar": candidatar,
            "motivo": motivo.strip(),
        }
    )


def _montar_prompt_avaliacao(curriculo: str, vaga: Vaga) -> str:
    return PROMPT_AVALIACAO_TEMPLATE.format(
        curriculo=curriculo,
        titulo=str(vaga.get("titulo", "")),
        empresa=str(vaga.get("empresa", "")),
        fonte=str(vaga.get("fonte", "")),
        url=str(vaga.get("url", "")),
        descricao=str(vaga.get("descricao", "")),
    )


def avaliar_vaga(
    vaga: Vaga,
    curriculo: str,
    *,
    contador_chamadas: dict[str, int] | None = None,
    max_chamadas: int | None = None,
    modelo: str | None = None,
) -> AvaliacaoVaga | None:
    """Avalia uma vaga com o LLM e retorna JSON validado.

    Em caso de JSON malformado, tenta uma vez mais. Se falhar, retorna None.
    """
    if (
        contador_chamadas is not None
        and max_chamadas is not None
        and contador_chamadas.get("total", 0) >= max_chamadas
    ):
        logger.warning(
            "Limite de chamadas LLM atingido (%s). Vaga '%s' não avaliada.",
            max_chamadas,
            vaga.get("titulo", ""),
        )
        return None

    prompt = _montar_prompt_avaliacao(curriculo, vaga)

    def _registrar_chamada() -> None:
        if contador_chamadas is not None:
            contador_chamadas["total"] = contador_chamadas.get("total", 0) + 1

    try:
        _registrar_chamada()
        resposta = chamar_llm(prompt, system=PROMPT_SISTEMA_AVALIACAO, modelo=modelo)
    except (RuntimeError, ValueError) as exc:
        logger.error(
            "Erro ao chamar LLM na avaliação da vaga '%s': %s",
            vaga.get("titulo", ""),
            exc,
        )
        return None

    try:
        return _validar_avaliacao(_extrair_json(resposta))
    except (ValueError, json.JSONDecodeError) as exc:
        logger.warning(
            "JSON inválido na avaliação da vaga '%s' (%s). Tentando reparar uma vez.",
            vaga.get("titulo", ""),
            exc,
        )

    # Segunda tentativa: pede reparo do JSON
    if (
        contador_chamadas is not None
        and max_chamadas is not None
        and contador_chamadas.get("total", 0) >= max_chamadas
    ):
        logger.warning(
            "Limite de chamadas LLM atingido no reparo (%s). Vaga '%s' não avaliada.",
            max_chamadas,
            vaga.get("titulo", ""),
        )
        return None

    try:
        _registrar_chamada()
        resposta_reparo = chamar_llm(
            PROMPT_REPARO_JSON.format(resposta_anterior=resposta),
            system=PROMPT_SISTEMA_AVALIACAO,
            modelo=modelo,
        )
        return _validar_avaliacao(_extrair_json(resposta_reparo))
    except (RuntimeError, ValueError, json.JSONDecodeError) as exc:
        logger.error(
            "Falha ao avaliar vaga '%s' após retry de JSON: %s",
            vaga.get("titulo", ""),
            exc,
        )
        return None
