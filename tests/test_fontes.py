"""Testes do módulo src.fontes (rede mockada)."""

from __future__ import annotations

from typing import Any

import pytest
import requests

from src import fontes


class RespostaMock:
    def __init__(
        self,
        *,
        status_code: int = 200,
        json_data: Any = None,
        content: bytes = b"",
        text: str = "",
    ) -> None:
        self.status_code = status_code
        self._json_data = json_data
        self.content = content
        self.text = text
        self.headers: dict[str, str] = {}

    def json(self) -> Any:
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            erro = requests.HTTPError(f"HTTP {self.status_code}")
            erro.response = self  # type: ignore[attr-defined]
            raise erro


def test_normalizar_vaga_remotive_mapeia_campos() -> None:
    item = {
        "id": 123,
        "url": "https://remotive.com/job/123",
        "title": "DevOps Engineer",
        "company_name": "Acme",
        "description": "<p>Desc</p>",
        "publication_date": "2026-12-14T20:34:41",
    }

    vaga = fontes.normalizar_vaga_remotive(item)

    assert vaga["id"] == "remotive-123"
    assert vaga["fonte"] == "remotive"
    assert vaga["titulo"] == "DevOps Engineer"
    assert vaga["empresa"] == "Acme"
    assert vaga["descricao"] == "<p>Desc</p>"
    assert vaga["url"] == "https://remotive.com/job/123"
    assert vaga["data"].startswith("2026-12-14T20:34:41")


def test_buscar_remotive_retorna_vagas_normalizadas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {
        "jobs": [
            {
                "id": 1,
                "url": "https://remotive.com/job/1",
                "title": "SRE",
                "company_name": "Foo",
                "description": "desc",
                "publication_date": "2026-12-14T20:34:41",
            }
        ]
    }
    chamadas: dict[str, Any] = {}

    def fake_get(
        url: str,
        *,
        params: Any = None,
        headers: Any = None,
        timeout: Any = None,
    ) -> RespostaMock:
        chamadas["url"] = url
        chamadas["params"] = params
        chamadas["headers"] = headers
        chamadas["timeout"] = timeout
        return RespostaMock(json_data=payload)

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    vagas = fontes.buscar_remotive(limite=2, termo="devops", timeout=10)

    assert len(vagas) == 1
    assert vagas[0]["id"] == "remotive-1"
    assert vagas[0]["fonte"] == "remotive"
    assert chamadas["url"] == fontes.REMOTIVE_API_URL
    assert chamadas["params"] == {"limit": 2, "search": "devops"}
    assert chamadas["timeout"] == 10
    assert "User-Agent" in chamadas["headers"]


def test_buscar_remotive_erro_http(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(status_code=500, json_data={"jobs": []})

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(requests.HTTPError):
        fontes.buscar_remotive()


def test_buscar_remotive_formato_invalido(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(json_data={"nope": []})

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(TypeError, match="lista 'jobs'"):
        fontes.buscar_remotive()


def test_normalizar_vaga_remoteok_mapeia_campos() -> None:
    item = {
        "id": "1139074",
        "position": "DevOps Engineer",
        "company": "Acme",
        "description": "<p>Desc</p>",
        "apply_url": "https://remoteok.com/remote-jobs/devops-1139074",
        "url": "https://remoteok.com/api/jobs/1139074",
        "date": "2026-12-17T02:40:07+00:00",
    }

    vaga = fontes.normalizar_vaga_remoteok(item)

    assert vaga["id"] == "remoteok-1139074"
    assert vaga["fonte"] == "remoteok"
    assert vaga["titulo"] == "DevOps Engineer"
    assert vaga["empresa"] == "Acme"
    assert vaga["descricao"] == "<p>Desc</p>"
    assert vaga["url"] == "https://remoteok.com/remote-jobs/devops-1139074"
    assert vaga["data"] == "2026-12-17T02:40:07+00:00"


def test_normalizar_vaga_remoteok_sem_id_usa_url() -> None:
    item = {
        "position": "SRE",
        "company": "Foo",
        "description": "desc",
        "url": "https://remoteok.com/remote-jobs/sre-2",
    }

    vaga = fontes.normalizar_vaga_remoteok(item)

    assert vaga["id"] == "remoteok-url-https://remoteok.com/remote-jobs/sre-2"
    assert vaga["url"] == "https://remoteok.com/remote-jobs/sre-2"
    assert vaga["data"] == ""


def test_buscar_remoteok_ignora_metadados_e_normaliza(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = [
        {"last_updated": 1797475207, "legal": "termos"},
        {
            "id": "1139074",
            "position": "DevOps Engineer",
            "company": "Acme",
            "description": "desc",
            "apply_url": "https://remoteok.com/remote-jobs/devops-1139074",
            "date": "2026-12-17T02:40:07+00:00",
        },
    ]
    chamadas: dict[str, Any] = {}

    def fake_get(
        url: str,
        *,
        params: Any = None,
        headers: Any = None,
        timeout: Any = None,
    ) -> RespostaMock:
        chamadas["url"] = url
        chamadas["params"] = params
        chamadas["headers"] = headers
        chamadas["timeout"] = timeout
        return RespostaMock(json_data=payload)

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    vagas = fontes.buscar_remoteok(timeout=10)

    assert len(vagas) == 1
    assert vagas[0]["id"] == "remoteok-1139074"
    assert vagas[0]["fonte"] == "remoteok"
    assert vagas[0]["titulo"] == "DevOps Engineer"
    assert chamadas["url"] == fontes.REMOTEOK_API_URL
    assert chamadas["params"] is None
    assert chamadas["timeout"] == 10
    assert "User-Agent" in chamadas["headers"]


def test_buscar_remoteok_erro_http(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(status_code=500, json_data=[])

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(requests.HTTPError):
        fontes.buscar_remoteok()


def test_buscar_remoteok_formato_invalido(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(json_data={"nope": []})

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(TypeError, match="lista de vagas"):
        fontes.buscar_remoteok()


def test_normalizar_vaga_himalayas_mapeia_campos() -> None:
    item = {
        "title": "DevOps Engineer",
        "companyName": "Acme",
        "description": "<p>Desc</p>",
        "pubDate": 1797557405,
        "guid": "https://himalayas.app/companies/acme/jobs/devops",
        "applicationLink": "https://himalayas.app/companies/acme/jobs/devops?utm_source=api",
    }

    vaga = fontes.normalizar_vaga_himalayas(item)

    assert vaga["id"] == (
        "himalayas-https://himalayas.app/companies/acme/jobs/devops"
    )
    assert vaga["fonte"] == "himalayas"
    assert vaga["titulo"] == "DevOps Engineer"
    assert vaga["empresa"] == "Acme"
    assert vaga["descricao"] == "<p>Desc</p>"
    assert vaga["url"].endswith("?utm_source=api")
    assert vaga["data"] == "2026-12-18T01:30:05+00:00"


def test_normalizar_vaga_himalayas_sem_guid_usa_link() -> None:
    item = {
        "title": "SRE",
        "companyName": "Foo",
        "applicationLink": "https://himalayas.app/jobs/sre",
        "pubDate": None,
    }

    vaga = fontes.normalizar_vaga_himalayas(item)

    assert vaga["id"] == "himalayas-url-https://himalayas.app/jobs/sre"
    assert vaga["url"] == "https://himalayas.app/jobs/sre"
    assert vaga["data"] == ""


def test_buscar_himalayas_normaliza_e_usa_cursor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {
        "totalCount": 1,
        "nextCursor": "proxima-pagina",
        "jobs": [
            {
                "title": "DevOps Engineer",
                "companyName": "Acme",
                "description": "desc",
                "pubDate": 1797557405,
                "guid": "https://himalayas.app/jobs/devops",
                "applicationLink": "https://himalayas.app/jobs/devops?utm_source=api",
            }
        ],
    }
    chamadas: dict[str, Any] = {}

    def fake_get(
        url: str,
        *,
        params: Any = None,
        headers: Any = None,
        timeout: Any = None,
    ) -> RespostaMock:
        chamadas["url"] = url
        chamadas["params"] = params
        chamadas["headers"] = headers
        chamadas["timeout"] = timeout
        return RespostaMock(json_data=payload)

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    vagas = fontes.buscar_himalayas(
        limite=5, cursor="  proxima  ", timeout=10
    )

    assert len(vagas) == 1
    assert vagas[0]["fonte"] == "himalayas"
    assert vagas[0]["titulo"] == "DevOps Engineer"
    assert chamadas["url"] == fontes.HIMALAYAS_API_URL
    assert chamadas["params"] == {"limit": 5, "cursor": "proxima"}
    assert chamadas["timeout"] == 10
    assert "User-Agent" in chamadas["headers"]


def test_buscar_himalayas_limita_pagina_a_20(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chamadas: dict[str, Any] = {}

    def fake_get(
        url: str,
        *,
        params: Any = None,
        headers: Any = None,
        timeout: Any = None,
    ) -> RespostaMock:
        chamadas["params"] = params
        return RespostaMock(json_data={"jobs": []})

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    assert fontes.buscar_himalayas(limite=100) == []
    assert chamadas["params"] == {"limit": 20}


def test_buscar_himalayas_erro_http(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(status_code=500, json_data={"jobs": []})

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(requests.HTTPError):
        fontes.buscar_himalayas()


def test_buscar_himalayas_formato_invalido(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(json_data={"nope": []})

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(TypeError, match="lista 'jobs'"):
        fontes.buscar_himalayas()


def test_normalizar_vaga_greenhouse_mapeia_campos() -> None:
    item = {
        "id": 8332467,
        "title": "DevOps Engineer",
        "company_name": "Acme",
        "content": "<p>Desc</p>",
        "absolute_url": "https://acme.com/jobs/8332467",
        "updated_at": "2026-12-15T17:31:50-05:00",
        "first_published": "2026-12-01T10:00:00-05:00",
    }

    vaga = fontes.normalizar_vaga_greenhouse(item, "acme")

    assert vaga["id"] == "greenhouse-acme-8332467"
    assert vaga["fonte"] == "greenhouse"
    assert vaga["titulo"] == "DevOps Engineer"
    assert vaga["empresa"] == "Acme"
    assert vaga["descricao"] == "<p>Desc</p>"
    assert vaga["url"] == "https://acme.com/jobs/8332467"
    assert vaga["data"] == "2026-12-15T17:31:50-05:00"


def test_normalizar_vaga_greenhouse_usa_nome_do_board() -> None:
    item = {
        "id": 1,
        "title": "SRE",
        "content": "desc",
        "absolute_url": "https://example.com/jobs/1",
        "first_published": "2026-12-01T10:00:00Z",
    }

    vaga = fontes.normalizar_vaga_greenhouse(item, "acme", "Acme Brasil")

    assert vaga["empresa"] == "Acme Brasil"
    assert vaga["data"] == "2026-12-01T10:00:00+00:00"


def test_buscar_greenhouse_normaliza_e_codifica_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {
        "jobs": [
            {
                "id": 1,
                "title": "DevOps Engineer",
                "company_name": "Acme",
                "content": "desc",
                "absolute_url": "https://acme.com/jobs/1",
                "updated_at": "2026-12-15T17:31:50-05:00",
            }
        ],
        "meta": {"total": 1},
    }
    chamadas: dict[str, Any] = {}

    def fake_get(
        url: str,
        *,
        params: Any = None,
        headers: Any = None,
        timeout: Any = None,
    ) -> RespostaMock:
        chamadas["url"] = url
        chamadas["params"] = params
        chamadas["headers"] = headers
        chamadas["timeout"] = timeout
        return RespostaMock(json_data=payload)

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    vagas = fontes.buscar_greenhouse("acme corp", nome="Acme", timeout=10)

    assert len(vagas) == 1
    assert vagas[0]["id"] == "greenhouse-acme corp-1"
    assert vagas[0]["fonte"] == "greenhouse"
    assert vagas[0]["empresa"] == "Acme"
    assert chamadas["url"].endswith("/v1/boards/acme%20corp/jobs")
    assert chamadas["params"] == {"content": "true"}
    assert chamadas["timeout"] == 10
    assert "User-Agent" in chamadas["headers"]


def test_buscar_greenhouse_token_vazio() -> None:
    with pytest.raises(ValueError, match="Token de board"):
        fontes.buscar_greenhouse("   ")


def test_buscar_greenhouse_erro_http(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(status_code=500, json_data={"jobs": []})

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(requests.HTTPError):
        fontes.buscar_greenhouse("acme")


def test_buscar_greenhouse_formato_invalido(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(json_data={"nope": []})

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(TypeError, match="lista 'jobs'"):
        fontes.buscar_greenhouse("acme")


def test_normalizar_vaga_lever_mapeia_campos() -> None:
    item = {
        "id": "abc-1",
        "text": "DevOps Engineer",
        "createdAt": 1796834086017,
        "hostedUrl": "https://jobs.lever.co/redoxengine/abc-1",
        "applyUrl": "https://jobs.lever.co/redoxengine/abc-1/apply",
        "descriptionPlain": "Linux Docker",
        "additionalPlain": "Benefícios",
        "lists": [
            {"text": "Requisitos", "content": "<p>Kubernetes</p>"},
        ],
    }

    vaga = fontes.normalizar_vaga_lever(item, "redoxengine", "Redox")

    assert vaga["id"] == "lever-redoxengine-abc-1"
    assert vaga["fonte"] == "lever"
    assert vaga["titulo"] == "DevOps Engineer"
    assert vaga["empresa"] == "Redox"
    assert "Linux Docker" in vaga["descricao"]
    assert "Benefícios" in vaga["descricao"]
    assert "Requisitos" in vaga["descricao"]
    assert "Kubernetes" in vaga["descricao"]
    assert vaga["url"] == "https://jobs.lever.co/redoxengine/abc-1"
    assert vaga["data"] == "2026-12-09T16:34:46.017000+00:00"


def test_normalizar_vaga_lever_sem_hosted_url_usa_apply() -> None:
    item = {
        "id": "abc-2",
        "text": "SRE",
        "applyUrl": "https://jobs.lever.co/acme/abc-2/apply",
    }

    vaga = fontes.normalizar_vaga_lever(item, "acme")

    assert vaga["empresa"] == "acme"
    assert vaga["url"] == "https://jobs.lever.co/acme/abc-2/apply"
    assert vaga["descricao"] == ""
    assert vaga["data"] == ""


def test_buscar_lever_normaliza_e_usa_mode_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = [
        {
            "id": "abc-1",
            "text": "DevOps Engineer",
            "createdAt": 1796834086017,
            "hostedUrl": "https://jobs.lever.co/redoxengine/abc-1",
            "descriptionPlain": "Linux Docker",
        }
    ]
    chamadas: dict[str, Any] = {}

    def fake_get(
        url: str,
        *,
        params: Any = None,
        headers: Any = None,
        timeout: Any = None,
    ) -> RespostaMock:
        chamadas["url"] = url
        chamadas["params"] = params
        chamadas["headers"] = headers
        chamadas["timeout"] = timeout
        return RespostaMock(json_data=payload)

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    vagas = fontes.buscar_lever("redoxengine", nome="Redox", timeout=10)

    assert len(vagas) == 1
    assert vagas[0]["id"] == "lever-redoxengine-abc-1"
    assert vagas[0]["fonte"] == "lever"
    assert vagas[0]["empresa"] == "Redox"
    assert chamadas["url"].endswith("/v0/postings/redoxengine")
    assert chamadas["params"] == {"mode": "json"}
    assert chamadas["timeout"] == 10
    assert "User-Agent" in chamadas["headers"]


def test_buscar_lever_empresa_vazia() -> None:
    with pytest.raises(ValueError, match="board do Lever"):
        fontes.buscar_lever("   ")


def test_buscar_lever_erro_http(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(status_code=500, json_data=[])

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(requests.HTTPError):
        fontes.buscar_lever("acme")


def test_buscar_lever_formato_invalido(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(json_data={"nope": []})

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(TypeError, match="lista de vagas"):
        fontes.buscar_lever("acme")


def test_buscar_wwr_rss_normaliza_itens(monkeypatch: pytest.MonkeyPatch) -> None:
    xml = b"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<rss version=\"2.0\"><channel>
  <item>
    <title>Acme: DevOps Engineer</title>
    <region>Anywhere</region>
    <category>DevOps</category>
    <description>&lt;p&gt;Remote&lt;/p&gt;</description>
    <pubDate>Thu, 19 Nov 2026 16:12:15 +0000</pubDate>
    <guid>https://weworkremotely.com/remote-jobs/acme-devops</guid>
    <link>https://weworkremotely.com/remote-jobs/acme-devops?utm_source=rss</link>
  </item>
</channel></rss>"""

    def fake_get(
        url: str,
        *,
        params: Any = None,
        headers: Any = None,
        timeout: Any = None,
    ) -> RespostaMock:
        assert url == fontes.WWR_RSS_URL
        assert timeout == 15
        return RespostaMock(content=xml)

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    vagas = fontes.buscar_wwr_rss(timeout=15)

    assert len(vagas) == 1
    vaga = vagas[0]
    assert vaga["fonte"] == "weworkremotely"
    assert vaga["empresa"] == "Acme"
    assert vaga["titulo"] == "DevOps Engineer"
    assert vaga["url"].startswith("https://weworkremotely.com/remote-jobs/acme-devops")
    assert vaga["id"].startswith(
        "wwr-https://weworkremotely.com/remote-jobs/acme-devops"
    )
    assert vaga["data"].startswith("2026-11-19T16:12:15")


def test_buscar_wwr_rss_xml_invalido(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(content=b"<rss><channel>")

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(ValueError, match="XML malformado"):
        fontes.buscar_wwr_rss()


def test_buscar_wwr_rss_sem_channel(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(*args: Any, **kwargs: Any) -> RespostaMock:
        return RespostaMock(content=b"<?xml version='1.0'?><rss version='2.0'></rss>")

    monkeypatch.setattr(fontes.requests, "get", fake_get)

    with pytest.raises(ValueError, match="sem elemento 'channel'"):
        fontes.buscar_wwr_rss()


def test_esperar_intervalo(monkeypatch: pytest.MonkeyPatch) -> None:
    chamado: dict[str, float] = {}

    def fake_sleep(valor: float) -> None:
        chamado["valor"] = valor

    monkeypatch.setattr(fontes.time, "sleep", fake_sleep)
    fontes._esperar_intervalo(2.5)
    assert chamado["valor"] == 2.5
