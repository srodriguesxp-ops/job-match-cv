"""Coleta de vagas a partir de fontes públicas (API/RSS).

Fontes: Remotive, RemoteOK, Himalayas, Greenhouse e Lever (API JSON) e WWR (RSS).
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, TypedDict
from urllib.parse import quote

import requests
from defusedxml.ElementTree import ParseError as XMLParseError
from defusedxml.ElementTree import fromstring as parse_xml_safe

logger = logging.getLogger(__name__)

REMOTIVE_API_URL = "https://remotive.com/api/remote-jobs"
WWR_RSS_URL = "https://weworkremotely.com/categories/remote-programming-jobs.rss"
REMOTEOK_API_URL = "https://remoteok.com/api"
HIMALAYAS_API_URL = "https://himalayas.app/jobs/api"
GREENHOUSE_JOBS_URL_TEMPLATE = (
    "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
)
LEVER_POSTINGS_URL_TEMPLATE = "https://api.lever.co/v0/postings/{company}"
USER_AGENT = "job-agent/0.1 (+https://github.com/local/job-agent; contato: local)"
TIMEOUT_PADRAO_SEGUNDOS = 30


class Vaga(TypedDict):
    id: str
    fonte: str
    titulo: str
    empresa: str
    descricao: str
    url: str
    data: str


def _headers() -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/rss+xml, */*",
    }


def _fazer_get(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: int = TIMEOUT_PADRAO_SEGUNDOS,
) -> requests.Response:
    resposta = requests.get(url, params=params, headers=_headers(), timeout=timeout)
    resposta.raise_for_status()
    return resposta


def _esperar_intervalo(intervalo_segundos: float) -> None:
    if intervalo_segundos > 0:
        logger.debug(
            "Aguardando %s segundos antes da próxima chamada HTTP", intervalo_segundos
        )
        time.sleep(intervalo_segundos)


def _normalizar_data(valor: Any) -> str:
    if valor is None or isinstance(valor, bool):
        return ""
    if isinstance(valor, (int, float)):
        # Himalayas usa Unix timestamp em segundos.
        try:
            return datetime.fromtimestamp(valor, tz=UTC).isoformat()
        except (OverflowError, OSError, ValueError):
            logger.warning("Não foi possível normalizar timestamp: %s", valor)
            return str(valor)

    texto = str(valor).strip()
    if not texto:
        return ""
    try:
        return parsedate_to_datetime(texto).isoformat()
    except (TypeError, ValueError, IndexError):
        pass
    try:
        # Formato ISO (Remotive usa YYYY-MM-DDTHH:MM:SS)
        return datetime.fromisoformat(texto).isoformat()
    except ValueError:
        logger.warning("Não foi possível normalizar data: %s", texto)
        return texto


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def normalizar_vaga_remotive(item: dict[str, Any]) -> Vaga:
    job_id = _texto(item.get("id"))
    url = _texto(item.get("url"))
    return {
        "id": f"remotive-{job_id}" if job_id else f"remotive-url-{url}",
        "fonte": "remotive",
        "titulo": _texto(item.get("title")),
        "empresa": _texto(item.get("company_name")),
        "descricao": _texto(item.get("description")),
        "url": url,
        "data": _normalizar_data(_texto(item.get("publication_date"))),
    }


def buscar_remotive(
    *,
    limite: int | None = None,
    termo: str | None = None,
    timeout: int = TIMEOUT_PADRAO_SEGUNDOS,
    intervalo_segundos: float = 0,
) -> list[Vaga]:
    """Busca vagas na API pública do Remotive.

    Docs: https://remotive.com/api/remote-jobs
    """
    params: dict[str, Any] = {}
    if limite is not None:
        params["limit"] = limite
    if termo:
        params["search"] = termo

    logger.info("Buscando vagas no Remotive (limite=%s, termo=%s)", limite, termo)
    resposta = _fazer_get(REMOTIVE_API_URL, params=params, timeout=timeout)
    payload = resposta.json()

    jobs = payload.get("jobs")
    if not isinstance(jobs, list):
        raise TypeError("Resposta do Remotive sem lista 'jobs' válida.")

    vagas: list[Vaga] = []
    for item in jobs:
        if not isinstance(item, dict):
            logger.warning("Item de vaga Remotive ignorado (formato inválido).")
            continue
        vagas.append(normalizar_vaga_remotive(item))

    logger.info("Remotive: %s vagas recebidas", len(vagas))
    _esperar_intervalo(intervalo_segundos)
    return vagas


def normalizar_vaga_remoteok(item: dict[str, Any]) -> Vaga:
    """Converte um item da API do RemoteOK para o formato normalizado."""
    job_id = _texto(item.get("id"))
    url = _texto(item.get("apply_url")) or _texto(item.get("url"))
    return {
        "id": f"remoteok-{job_id}" if job_id else f"remoteok-url-{url}",
        "fonte": "remoteok",
        "titulo": _texto(item.get("position")),
        "empresa": _texto(item.get("company")),
        "descricao": _texto(item.get("description")),
        "url": url,
        "data": _normalizar_data(_texto(item.get("date"))),
    }


def buscar_remoteok(
    *,
    url: str = REMOTEOK_API_URL,
    timeout: int = TIMEOUT_PADRAO_SEGUNDOS,
    intervalo_segundos: float = 0,
) -> list[Vaga]:
    """Busca vagas na API pública do RemoteOK.

    A resposta é uma lista cujo primeiro item contém metadados (sem 'id');
    esse item é ignorado.
    """
    logger.info("Buscando vagas no RemoteOK: %s", url)
    resposta = _fazer_get(url, timeout=timeout)
    payload = resposta.json()

    if not isinstance(payload, list):
        raise TypeError("Resposta do RemoteOK sem lista de vagas válida.")

    vagas: list[Vaga] = []
    for item in payload:
        if not isinstance(item, dict):
            logger.warning("Item de vaga RemoteOK ignorado (formato inválido).")
            continue
        # O primeiro item da API contém apenas metadados (last_updated/legal).
        if not item.get("id") and not item.get("position") and not item.get("url"):
            continue
        vagas.append(normalizar_vaga_remoteok(item))

    logger.info("RemoteOK: %s vagas recebidas", len(vagas))
    _esperar_intervalo(intervalo_segundos)
    return vagas


def normalizar_vaga_himalayas(item: dict[str, Any]) -> Vaga:
    """Converte um item da API da Himalayas para o formato normalizado."""
    guid = _texto(item.get("guid"))
    application_link = _texto(item.get("applicationLink"))
    return {
        "id": f"himalayas-{guid}" if guid else f"himalayas-url-{application_link}",
        "fonte": "himalayas",
        "titulo": _texto(item.get("title")),
        "empresa": _texto(item.get("companyName")),
        "descricao": _texto(item.get("description")),
        # Termos da API exigem o link da Himalayas (applicationLink), não o da empresa.
        "url": application_link,
        "data": _normalizar_data(item.get("pubDate")),
    }


def buscar_himalayas(
    *,
    limite: int = 20,
    cursor: str | None = None,
    url: str = HIMALAYAS_API_URL,
    timeout: int = TIMEOUT_PADRAO_SEGUNDOS,
    intervalo_segundos: float = 0,
) -> list[Vaga]:
    """Busca uma página de vagas na API pública da Himalayas.

    A API limita ``limite`` a 20; ``cursor`` deve vir de ``nextCursor``.
    """
    limite_ajustado = max(1, min(int(limite), 20))
    params: dict[str, Any] = {"limit": limite_ajustado}
    if cursor and cursor.strip():
        params["cursor"] = cursor.strip()

    logger.info(
        "Buscando vagas na Himalayas (limite=%s, cursor=%s)",
        limite_ajustado,
        bool(params.get("cursor")),
    )
    resposta = _fazer_get(url, params=params, timeout=timeout)
    payload = resposta.json()

    if not isinstance(payload, dict):
        raise TypeError("Resposta da Himalayas sem objeto JSON válido.")
    jobs = payload.get("jobs")
    if not isinstance(jobs, list):
        raise TypeError("Resposta da Himalayas sem lista 'jobs' válida.")

    vagas: list[Vaga] = []
    for item in jobs:
        if not isinstance(item, dict):
            logger.warning("Item de vaga Himalayas ignorado (formato inválido).")
            continue
        vagas.append(normalizar_vaga_himalayas(item))

    logger.info("Himalayas: %s vagas recebidas", len(vagas))
    _esperar_intervalo(intervalo_segundos)
    return vagas


def normalizar_vaga_greenhouse(
    item: dict[str, Any], token: str, nome_board: str | None = None
) -> Vaga:
    """Converte um item da API pública de boards do Greenhouse."""
    job_id = _texto(item.get("id"))
    url = _texto(item.get("absolute_url"))
    identificador = f"greenhouse-{token}-{job_id}" if job_id else (
        f"greenhouse-{token}-url-{url}"
    )
    return {
        "id": identificador,
        "fonte": "greenhouse",
        "titulo": _texto(item.get("title")),
        "empresa": _texto(item.get("company_name")) or _texto(nome_board),
        "descricao": _texto(item.get("content")),
        "url": url,
        "data": _normalizar_data(item.get("updated_at") or item.get("first_published")),
    }


def buscar_greenhouse(
    token: str,
    *,
    nome: str | None = None,
    timeout: int = TIMEOUT_PADRAO_SEGUNDOS,
    intervalo_segundos: float = 0,
) -> list[Vaga]:
    """Busca vagas de um board público do Greenhouse listado no config.yaml."""
    token_limpo = _texto(token)
    if not token_limpo:
        raise ValueError("Token de board Greenhouse não informado.")

    url = GREENHOUSE_JOBS_URL_TEMPLATE.format(token=quote(token_limpo, safe=""))
    logger.info("Buscando vagas no Greenhouse (board=%s)", nome or token_limpo)
    resposta = _fazer_get(url, params={"content": "true"}, timeout=timeout)
    payload = resposta.json()

    if not isinstance(payload, dict):
        raise TypeError("Resposta do Greenhouse sem objeto JSON válido.")
    jobs = payload.get("jobs")
    if not isinstance(jobs, list):
        raise TypeError("Resposta do Greenhouse sem lista 'jobs' válida.")

    vagas: list[Vaga] = []
    for item in jobs:
        if not isinstance(item, dict):
            logger.warning("Item de vaga Greenhouse ignorado (formato inválido).")
            continue
        vagas.append(normalizar_vaga_greenhouse(item, token_limpo, nome))

    logger.info("Greenhouse (%s): %s vagas recebidas", nome or token_limpo, len(vagas))
    _esperar_intervalo(intervalo_segundos)
    return vagas


def _descricao_lever(item: dict[str, Any]) -> str:
    """Junta descrição, texto adicional e listas extras do Lever."""
    partes = [_texto(item.get("descriptionPlain"))]
    partes.append(_texto(item.get("additionalPlain")))

    listas = item.get("lists")
    if isinstance(listas, list):
        for bloco in listas:
            if not isinstance(bloco, dict):
                continue
            partes.append(_texto(bloco.get("text")))
            partes.append(_texto(bloco.get("content")))

    return "\n\n".join(parte for parte in partes if parte)


def _normalizar_data_milissegundos(valor: Any) -> str:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return _normalizar_data(valor)
    return _normalizar_data(valor / 1000)


def normalizar_vaga_lever(
    item: dict[str, Any], company: str, nome: str | None = None
) -> Vaga:
    """Converte um item da API pública de postings do Lever."""
    companhia = _texto(company)
    job_id = _texto(item.get("id"))
    url = _texto(item.get("hostedUrl")) or _texto(item.get("applyUrl"))
    identificador = f"lever-{companhia}-{job_id}" if job_id else (
        f"lever-{companhia}-url-{url}"
    )
    return {
        "id": identificador,
        "fonte": "lever",
        "titulo": _texto(item.get("text")),
        "empresa": _texto(nome) or companhia,
        "descricao": _descricao_lever(item),
        "url": url,
        "data": _normalizar_data_milissegundos(item.get("createdAt")),
    }


def buscar_lever(
    company: str,
    *,
    nome: str | None = None,
    timeout: int = TIMEOUT_PADRAO_SEGUNDOS,
    intervalo_segundos: float = 0,
) -> list[Vaga]:
    """Busca vagas de um board público do Lever listado no config.yaml."""
    companhia = _texto(company)
    if not companhia:
        raise ValueError("Empresa/board do Lever não informado.")

    url = LEVER_POSTINGS_URL_TEMPLATE.format(
        company=quote(companhia, safe="")
    )
    logger.info("Buscando vagas no Lever (board=%s)", nome or companhia)
    resposta = _fazer_get(url, params={"mode": "json"}, timeout=timeout)
    payload = resposta.json()

    if not isinstance(payload, list):
        raise TypeError("Resposta do Lever sem lista de vagas válida.")

    vagas: list[Vaga] = []
    for item in payload:
        if not isinstance(item, dict):
            logger.warning("Item de vaga Lever ignorado (formato inválido).")
            continue
        vagas.append(normalizar_vaga_lever(item, companhia, nome))

    logger.info("Lever (%s): %s vagas recebidas", nome or companhia, len(vagas))
    _esperar_intervalo(intervalo_segundos)
    return vagas


def _texto_xml(elemento: Any, tag: str) -> str:
    if elemento is None:
        return ""
    achado = elemento.find(tag)
    if achado is None or achado.text is None:
        return ""
    return achado.text.strip()


def normalizar_vaga_wwr(item: Any) -> Vaga:
    guid = _texto_xml(item, "guid") or _texto_xml(item, "link")
    link = _texto_xml(item, "link")
    titulo = _texto_xml(item, "title")
    empresa = ""
    # WWR costuma usar "Empresa: Título" no title; tenta separar.
    if ": " in titulo:
        partes = titulo.split(": ", 1)
        if len(partes) == 2 and partes[0].strip() and partes[1].strip():
            empresa, titulo = partes[0].strip(), partes[1].strip()

    return {
        "id": f"wwr-{guid}" if guid else f"wwr-url-{link}",
        "fonte": "weworkremotely",
        "titulo": titulo,
        "empresa": empresa,
        "descricao": _texto_xml(item, "description"),
        "url": link or guid,
        "data": _normalizar_data(_texto_xml(item, "pubDate")),
    }


def buscar_wwr_rss(
    *,
    url: str = WWR_RSS_URL,
    timeout: int = TIMEOUT_PADRAO_SEGUNDOS,
    intervalo_segundos: float = 0,
) -> list[Vaga]:
    """Busca vagas no feed RSS público do We Work Remotely."""
    logger.info("Buscando vagas no RSS do We Work Remotely: %s", url)
    resposta = _fazer_get(url, timeout=timeout)

    try:
        root = parse_xml_safe(resposta.content)
    except XMLParseError as exc:
        raise ValueError("RSS do We Work Remotely inválido (XML malformado).") from exc

    channel = root.find("channel")
    if channel is None:
        raise ValueError("RSS do We Work Remotely sem elemento 'channel'.")

    vagas: list[Vaga] = []
    for item in channel.findall("item"):
        vagas.append(normalizar_vaga_wwr(item))

    logger.info("We Work Remotely: %s vagas recebidas", len(vagas))
    _esperar_intervalo(intervalo_segundos)
    return vagas
