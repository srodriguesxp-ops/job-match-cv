"""Testes do módulo src.llm (chamadas ao LLM são mockadas)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from openai import OpenAIError

from src import llm


def _resposta_mock(conteudo: str) -> SimpleNamespace:
    """Monta um objeto de resposta no formato esperado pelo litellm."""
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=conteudo))]
    )


def test_chamar_llm_retorna_texto_da_resposta(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setenv("LLM_API_KEY", "chave-teste")

    chamadas: dict[str, object] = {}

    def fake_completion(**kwargs: object) -> SimpleNamespace:
        chamadas.update(kwargs)
        return _resposta_mock("resposta esperada")

    monkeypatch.setattr(llm, "completion", fake_completion)

    resultado = llm.chamar_llm("Olá", system="Sistema teste")

    assert resultado == "resposta esperada"
    assert chamadas["model"] == "openai/gpt-4o-mini"
    assert chamadas["api_key"] == "chave-teste"
    assert chamadas["messages"] == [
        {"role": "system", "content": "Sistema teste"},
        {"role": "user", "content": "Olá"},
    ]


def test_chamar_llm_usa_modelo_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "modelo-fallback")
    monkeypatch.setenv("LLM_API_KEY", "chave-teste")

    chamadas: dict[str, object] = {}

    def fake_completion(**kwargs: object) -> SimpleNamespace:
        chamadas.update(kwargs)
        return _resposta_mock("ok")

    monkeypatch.setattr(llm, "completion", fake_completion)

    resultado = llm.chamar_llm("Olá", modelo="modelo-da-etapa")

    assert resultado == "ok"
    assert chamadas["model"] == "modelo-da-etapa"


def test_chamar_llm_usa_prompt_sistema_padrao(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setenv("LLM_API_KEY", "chave-teste")

    chamadas: dict[str, object] = {}

    def fake_completion(**kwargs: object) -> SimpleNamespace:
        chamadas.update(kwargs)
        return _resposta_mock("ok")

    monkeypatch.setattr(llm, "completion", fake_completion)

    resultado = llm.chamar_llm("Pergunta")

    assert resultado == "ok"
    mensagens = chamadas["messages"]
    assert isinstance(mensagens, list)
    assert mensagens[0]["role"] == "system"
    assert mensagens[0]["content"] == llm.PROMPT_SISTEMA_PADRAO
    assert mensagens[1] == {"role": "user", "content": "Pergunta"}


def test_chamar_llm_falha_sem_modelo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("LLM_API_KEY", "chave-teste")

    with pytest.raises(ValueError, match="LLM_MODEL"):
        llm.chamar_llm("Olá")


def test_chamar_llm_falha_sem_chave(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setenv("LLM_API_KEY", "")

    with pytest.raises(ValueError, match="LLM_API_KEY"):
        llm.chamar_llm("Olá")


def test_chamar_llm_falha_prompt_vazio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setenv("LLM_API_KEY", "chave-teste")

    with pytest.raises(ValueError, match="prompt"):
        llm.chamar_llm("   ")


def test_chamar_llm_falha_resposta_vazia(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setenv("LLM_API_KEY", "chave-teste")

    def fake_completion(**kwargs: object) -> SimpleNamespace:
        return _resposta_mock("   ")

    monkeypatch.setattr(llm, "completion", fake_completion)

    with pytest.raises(ValueError, match="resposta vazia"):
        llm.chamar_llm("Olá")


def test_chamar_llm_falha_resposta_formato_invalido(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setenv("LLM_API_KEY", "chave-teste")

    def fake_completion(**kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(choices=[])

    monkeypatch.setattr(llm, "completion", fake_completion)

    with pytest.raises(RuntimeError, match="formato inesperado"):
        llm.chamar_llm("Olá")


def test_chamar_llm_propaga_erro_do_provedor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setenv("LLM_API_KEY", "chave-teste")

    def fake_completion(**kwargs: object) -> SimpleNamespace:
        raise OpenAIError("falha de rede")

    monkeypatch.setattr(llm, "completion", fake_completion)

    with pytest.raises(RuntimeError, match="Falha ao chamar o provedor de LLM"):
        llm.chamar_llm("Olá")
