"""Testes do módulo src.avaliar (pré-filtro, dedup, avaliação com LLM mockado)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import avaliar
from src.fontes import Vaga


def _vaga(
    *,
    vaga_id: str = "remotive-1",
    titulo: str = "DevOps Engineer",
    empresa: str = "Acme",
    descricao: str = "Linux, Docker, AWS",
    url: str = "https://exemplo.com/1",
    fonte: str = "remotive",
) -> Vaga:
    return {
        "id": vaga_id,
        "fonte": fonte,
        "titulo": titulo,
        "empresa": empresa,
        "descricao": descricao,
        "url": url,
        "data": "2026-01-01T00:00:00+00:00",
    }


def test_pre_filtro_mantem_vaga_por_palavra_chave() -> None:
    vagas = [
        _vaga(titulo="DevOps Engineer"),
        _vaga(vaga_id="remotive-2", titulo="Product Designer", descricao="Figma"),
    ]
    selecionadas = avaliar.pre_filtrar_vagas(vagas, ["devops", "sre"])
    assert [v["id"] for v in selecionadas] == ["remotive-1"]


def test_pre_filtro_sem_palavras_retorna_todas() -> None:
    vagas = [_vaga(), _vaga(vaga_id="remotive-2", titulo="Outra")]
    assert avaliar.pre_filtrar_vagas(vagas, []) == vagas


def test_pre_filtro_nivel_exige_estagio_no_titulo() -> None:
    vagas = [
        _vaga(vaga_id="estagio-1", titulo="Estágio em DevOps"),
        _vaga(vaga_id="estagio-2", titulo="Software Engineer Intern"),
        _vaga(vaga_id="senior", titulo="Senior DevOps Engineer", descricao="Vaga com estágio para juniors"),
    ]
    niveis = ["estagio", "estagiario", "intern", "internship"]

    selecionadas = avaliar.pre_filtrar_vagas(vagas, ["devops", "software"], niveis)

    assert [v["id"] for v in selecionadas] == ["estagio-1", "estagio-2"]


def test_pre_filtro_nao_seleciona_vaga_fora_da_area_por_descricao() -> None:
    vaga = _vaga(
        titulo="Advertising Content Intern",
        descricao="Usamos AI e data analytics para campanhas",
    )
    assert not avaliar.vaga_passa_pre_filtro(
        vaga, ["ai", "data"], ["intern"]
    )


def test_pre_filtro_ignora_acentos_e_maiusculas() -> None:
    vaga = _vaga(titulo="ESTÁGIO EM ENGENHARIA DE DADOS")
    assert avaliar.vaga_passa_pre_filtro(
        vaga, ["DADOS"], ["estagio"]
    )


def test_pre_filtro_termo_curto_nao_bate_no_meio_de_palavra() -> None:
    # "ia" não deve casar dentro de "engenharia"; "ai" casa "AI".
    sem_ia = _vaga(titulo="Estágio em Engenharia de Software")
    com_ai = _vaga(titulo="Estágio em AI Engineering")
    com_ia = _vaga(titulo="Estágio em Engenharia de IA")
    niveis = ["estagio"]

    assert not avaliar.vaga_passa_pre_filtro(sem_ia, ["ia"], niveis)
    assert avaliar.vaga_passa_pre_filtro(com_ai, ["ai"], niveis)
    assert avaliar.vaga_passa_pre_filtro(com_ia, ["ia"], niveis)


def test_deduplicacao_filtra_vistas_e_salva(tmp_path: Path) -> None:
    caminho = tmp_path / "vagas_vistas.json"
    caminho.write_text(json.dumps(["remotive-1"]), encoding="utf-8")

    vistas = avaliar.carregar_vagas_vistas(str(caminho))
    assert vistas == {"remotive-1"}

    novas = avaliar.filtrar_vagas_novas(
        [_vaga(vaga_id="remotive-1"), _vaga(vaga_id="remotive-2")], vistas
    )
    assert [v["id"] for v in novas] == ["remotive-2"]

    avaliar.marcar_vaga_vista(vistas, "remotive-2")
    avaliar.salvar_vagas_vistas(str(caminho), vistas)

    salvo = json.loads(caminho.read_text(encoding="utf-8"))
    assert salvo == ["remotive-1", "remotive-2"]


def test_carregar_vagas_vistas_arquivo_inexistente(tmp_path: Path) -> None:
    assert avaliar.carregar_vagas_vistas(str(tmp_path / "nao_existe.json")) == set()


def test_avaliar_vaga_json_valido(monkeypatch: pytest.MonkeyPatch) -> None:
    resposta = json.dumps(
        {
            "nota": 8.5,
            "atende": ["Linux", "Docker"],
            "falta": ["Kubernetes"],
            "candidatar": True,
            "motivo": "Boa aderência geral.",
        },
        ensure_ascii=False,
    )
    chamadas = {"n": 0}

    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        chamadas["n"] += 1
        chamadas["prompt"] = prompt
        chamadas["system"] = system
        return resposta

    monkeypatch.setattr(avaliar, "chamar_llm", fake_chamar_llm)

    contador = {"total": 0}
    resultado = avaliar.avaliar_vaga(
        _vaga(), "Currículo base", contador_chamadas=contador, max_chamadas=10
    )

    assert resultado is not None
    assert resultado["nota"] == 8.5
    assert resultado["atende"] == ["Linux", "Docker"]
    assert resultado["falta"] == ["Kubernetes"]
    assert resultado["candidatar"] is True
    assert resultado["motivo"] == "Boa aderência geral."
    assert chamadas["n"] == 1
    assert contador["total"] == 1
    assert "DevOps Engineer" in str(chamadas["prompt"])
    assert "Currículo base" in str(chamadas["prompt"])
    assert chamadas["system"] == avaliar.PROMPT_SISTEMA_AVALIACAO


def test_avaliar_vaga_json_malformado_tenta_reparar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    respostas = [
        "não é json",
        json.dumps(
            {
                "nota": 6,
                "atende": ["Linux"],
                "falta": ["Terraform"],
                "candidatar": False,
                "motivo": "Falta IaC.",
            }
        ),
    ]
    chamadas: list[dict[str, str | None]] = []

    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        chamadas.append({"prompt": prompt, "system": system})
        return respostas[len(chamadas) - 1]

    monkeypatch.setattr(avaliar, "chamar_llm", fake_chamar_llm)

    contador = {"total": 0}
    resultado = avaliar.avaliar_vaga(
        _vaga(), "Currículo base", contador_chamadas=contador, max_chamadas=10
    )

    assert resultado is not None
    assert resultado["nota"] == 6.0
    assert resultado["candidatar"] is False
    assert len(chamadas) == 2
    assert contador["total"] == 2
    assert "Resposta anterior" in str(chamadas[1]["prompt"])


def test_avaliar_vaga_json_malformado_duas_vezes_retorna_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        return "{invalido"

    monkeypatch.setattr(avaliar, "chamar_llm", fake_chamar_llm)

    contador = {"total": 0}
    resultado = avaliar.avaliar_vaga(
        _vaga(), "Currículo base", contador_chamadas=contador, max_chamadas=10
    )

    assert resultado is None
    assert contador["total"] == 2


def test_avaliar_vaga_erro_rede_llm_retorna_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        raise RuntimeError("Falha ao chamar o provedor de LLM.")

    monkeypatch.setattr(avaliar, "chamar_llm", fake_chamar_llm)

    contador = {"total": 0}
    resultado = avaliar.avaliar_vaga(
        _vaga(), "Currículo base", contador_chamadas=contador, max_chamadas=10
    )

    assert resultado is None
    assert contador["total"] == 1


def test_avaliar_vaga_respeita_limite_de_chamadas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_chamar_llm(
    prompt: str, system: str | None = None, modelo: str | None = None
) -> str:
        raise AssertionError("não deveria chamar LLM")

    monkeypatch.setattr(avaliar, "chamar_llm", fake_chamar_llm)

    contador = {"total": 5}
    resultado = avaliar.avaliar_vaga(
        _vaga(), "Currículo base", contador_chamadas=contador, max_chamadas=5
    )

    assert resultado is None
    assert contador["total"] == 5


def test_avaliar_vaga_passar_modelo_para_chamar_llm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resposta = json.dumps(
        {
            "nota": 7.5,
            "atende": ["Linux"],
            "falta": [],
            "candidatar": True,
            "motivo": "Aderência suficiente.",
        }
    )
    modelos_recebidos: list[str | None] = []

    def fake_chamar_llm(
        prompt: str, system: str | None = None, modelo: str | None = None
    ) -> str:
        modelos_recebidos.append(modelo)
        return resposta

    monkeypatch.setattr(avaliar, "chamar_llm", fake_chamar_llm)

    resultado = avaliar.avaliar_vaga(
        _vaga(), "Currículo base", modelo="gemini-3.5-flash-lite"
    )

    assert resultado is not None
    assert modelos_recebidos == ["gemini-3.5-flash-lite"]
