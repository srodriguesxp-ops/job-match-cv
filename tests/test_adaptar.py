"""Testes do módulo src.adaptar (LLM mockado)."""

from __future__ import annotations

import json

import pytest

from src import adaptar
from src.avaliar import AvaliacaoVaga
from src.fontes import Vaga


def _vaga() -> Vaga:
    return {
        "id": "remotive-1",
        "fonte": "remotive",
        "titulo": "DevOps Engineer",
        "empresa": "Acme",
        "descricao": "Looking for Linux and Docker experience.",
        "url": "https://exemplo.com/1",
        "data": "2026-01-01T00:00:00+00:00",
    }


def _avaliacao() -> AvaliacaoVaga:
    return AvaliacaoVaga(
        {
            "nota": 8.0,
            "atende": ["Linux"],
            "falta": ["Kubernetes"],
            "candidatar": True,
            "motivo": "Boa base.",
        }
    )


def test_adaptar_curriculo_sucesso_sem_inconsistencias(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    respostas = [
        "# Currículo Adaptado\n- Experiência com Linux",
        json.dumps({"tem_inconsistencias": False, "afirmacoes_sem_base": []}),
    ]
    chamadas: list[dict[str, str | None]] = []

    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        chamadas.append({"prompt": prompt, "system": system})
        return respostas[len(chamadas) - 1]

    monkeypatch.setattr(adaptar, "chamar_llm", fake_chamar_llm)
    contador = {"total": 0}
    resultado = adaptar.adaptar_curriculo(
        _vaga(),
        "Currículo base com Linux",
        _avaliacao(),
        contador_chamadas=contador,
        max_chamadas=10,
    )

    assert resultado is not None
    assert resultado["curriculo_adaptado"].startswith("# Currículo Adaptado")
    assert resultado["revisar_manualmente"] is False
    assert resultado["afirmacoes_sem_base"] == []
    assert resultado["status_checagem"] == "ok"
    assert contador["total"] == 2
    assert "SOMENTE informações" in str(chamadas[0]["prompt"])
    assert "Currículo base com Linux" in str(chamadas[0]["prompt"])
    assert chamadas[1]["system"] == adaptar.PROMPT_SISTEMA_CHECAGEM


def test_adaptar_curriculo_marca_revisao_quando_inconsistente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    respostas = [
        "# Currículo\n- Certificação AWS Solutions Architect",
        json.dumps(
            {
                "tem_inconsistencias": True,
                "afirmacoes_sem_base": [
                    "Certificação AWS Solutions Architect não aparece no original"
                ],
            }
        ),
    ]

    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        return respostas.pop(0)

    monkeypatch.setattr(adaptar, "chamar_llm", fake_chamar_llm)
    contador = {"total": 0}
    resultado = adaptar.adaptar_curriculo(
        _vaga(),
        "Currículo base sem AWS cert",
        _avaliacao(),
        contador_chamadas=contador,
    )

    assert resultado is not None
    assert resultado["revisar_manualmente"] is True
    assert resultado["status_checagem"] == "inconsistencias_encontradas"
    assert len(resultado["afirmacoes_sem_base"]) == 1
    assert contador["total"] == 2


def test_checagem_repara_json_malformado(monkeypatch: pytest.MonkeyPatch) -> None:
    respostas = [
        "# CV\n- Linux",
        "json quebrado",
        json.dumps({"tem_inconsistencias": False, "afirmacoes_sem_base": []}),
    ]

    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        return respostas.pop(0)

    monkeypatch.setattr(adaptar, "chamar_llm", fake_chamar_llm)
    contador = {"total": 0}
    resultado = adaptar.adaptar_curriculo(
        _vaga(),
        "Currículo base",
        _avaliacao(),
        contador_chamadas=contador,
        max_chamadas=10,
    )

    assert resultado is not None
    assert resultado["revisar_manualmente"] is False
    assert contador["total"] == 3  # adaptação + checagem inválida + reparo


def test_checagem_indisponivel_marca_revisao(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        if "Verifique se o currículo adaptado" in prompt or "Resposta anterior" in prompt:
            raise RuntimeError("Falha ao chamar o provedor de LLM.")
        return "# CV\n- Linux"

    monkeypatch.setattr(adaptar, "chamar_llm", fake_chamar_llm)
    contador = {"total": 0}
    resultado = adaptar.adaptar_curriculo(
        _vaga(),
        "Currículo base",
        _avaliacao(),
        contador_chamadas=contador,
        max_chamadas=10,
    )

    assert resultado is not None
    assert resultado["revisar_manualmente"] is True
    assert resultado["status_checagem"] == "checagem_indisponivel"
    assert contador["total"] == 2


def test_adaptar_curriculo_falha_na_adaptacao(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        raise RuntimeError("erro rede")

    monkeypatch.setattr(adaptar, "chamar_llm", fake_chamar_llm)
    contador = {"total": 0}
    resultado = adaptar.adaptar_curriculo(
        _vaga(),
        "Currículo base",
        _avaliacao(),
        contador_chamadas=contador,
        max_chamadas=10,
    )

    assert resultado is None
    assert contador["total"] == 1


def test_adaptar_curriculo_respeita_limite_antes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        raise AssertionError("não deveria chamar")

    monkeypatch.setattr(adaptar, "chamar_llm", fake_chamar_llm)
    contador = {"total": 10}
    resultado = adaptar.adaptar_curriculo(
        _vaga(),
        "Currículo base",
        _avaliacao(),
        contador_chamadas=contador,
        max_chamadas=10,
    )
    assert resultado is None
    assert contador["total"] == 10


def test_adaptar_curriculo_base_vazia() -> None:
    resultado = adaptar.adaptar_curriculo(_vaga(), "   ", _avaliacao())
    assert resultado is None


def test_adaptar_curriculo_usa_modelo_na_adaptacao_e_checagem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    respostas = [
        "# Currículo Adaptado\n- Experiência com Linux",
        json.dumps({"tem_inconsistencias": False, "afirmacoes_sem_base": []}),
    ]
    modelos_recebidos: list[str | None] = []

    def fake_chamar_llm(
        prompt: str, system: str | None = None, modelo: str | None = None
    ) -> str:
        modelos_recebidos.append(modelo)
        return respostas.pop(0)

    monkeypatch.setattr(adaptar, "chamar_llm", fake_chamar_llm)

    resultado = adaptar.adaptar_curriculo(
        _vaga(),
        "Currículo base com Linux",
        _avaliacao(),
        modelo="gemini-3.8-flash",
    )

    assert resultado is not None
    assert modelos_recebidos == ["gemini-3.8-flash", "gemini-3.8-flash"]
