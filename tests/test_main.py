"""Testes do CLI (src.main)."""

from __future__ import annotations

from pathlib import Path

import requests

from src import main
from src.avaliar import AvaliacaoVaga
from src.fontes import Vaga


def _vaga() -> Vaga:
    return {
        "id": "remotive-1",
        "fonte": "remotive",
        "titulo": "DevOps Engineer",
        "empresa": "Acme",
        "descricao": "Linux Docker",
        "url": "https://exemplo.com/1",
        "data": "2026-01-01T00:00:00+00:00",
    }


def test_montar_parser_argumentos() -> None:
    parser = main.montar_parser()
    args = parser.parse_args(
        [
            "--max-vagas",
            "5",
            "--nota-minima",
            "8",
            "--dry-run",
            "--log-level",
            "DEBUG",
        ]
    )
    assert args.max_vagas == 5
    assert args.nota_minima == 8.0
    assert args.dry_run is True
    assert args.log_level == "DEBUG"


def test_coletar_vagas_inclui_todas_as_fontes_e_continua_se_falha(
    monkeypatch,
) -> None:
    vaga_remotive = _vaga()
    vaga_greenhouse: Vaga = {
        **_vaga(),
        "id": "greenhouse-acme-1",
        "fonte": "greenhouse",
    }
    vaga_lever: Vaga = {**_vaga(), "id": "lever-acme-1", "fonte": "lever"}
    vaga_himalayas: Vaga = {
        **_vaga(),
        "id": "himalayas-1",
        "fonte": "himalayas",
    }
    vaga_wwr: Vaga = {**_vaga(), "id": "wwr-1", "fonte": "weworkremotely"}

    def fake_remotive(*, intervalo_segundos: float = 0) -> list[Vaga]:
        assert intervalo_segundos == 0
        return [vaga_remotive]

    def fake_remoteok(*, intervalo_segundos: float = 0) -> list[Vaga]:
        raise requests.RequestException("RemoteOK indisponível")

    def fake_himalayas(*, intervalo_segundos: float = 0) -> list[Vaga]:
        return [vaga_himalayas]

    def fake_greenhouse(
        token: str, *, nome: str | None = None, intervalo_segundos: float = 0
    ) -> list[Vaga]:
        assert token == "acme"
        assert nome == "Acme"
        return [vaga_greenhouse]

    def fake_lever(
        company: str, *, nome: str | None = None, intervalo_segundos: float = 0
    ) -> list[Vaga]:
        assert company == "acme"
        assert nome == "Acme"
        return [vaga_lever]

    def fake_wwr(*, intervalo_segundos: float = 0) -> list[Vaga]:
        return [vaga_wwr]

    monkeypatch.setattr(main, "buscar_remotive", fake_remotive)
    monkeypatch.setattr(main, "buscar_remoteok", fake_remoteok)
    monkeypatch.setattr(main, "buscar_himalayas", fake_himalayas)
    monkeypatch.setattr(main, "buscar_greenhouse", fake_greenhouse)
    monkeypatch.setattr(main, "buscar_lever", fake_lever)
    monkeypatch.setattr(main, "buscar_wwr_rss", fake_wwr)

    config = {
        "intervalo_minimo_entre_chamadas_segundos": 0,
        "boards_greenhouse": [{"name": "Acme", "token": "acme"}],
        "boards_lever": [{"name": "Acme", "company": "acme"}],
    }
    vagas = main._coletar_vagas(config)

    assert [v["fonte"] for v in vagas] == [
        "remotive",
        "himalayas",
        "greenhouse",
        "lever",
        "weworkremotely",
    ]


def test_executar_dry_run_nao_chama_llm(monkeypatch, tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "palavras_chave: [devops]\n"
        "nota_minima: 7\n"
        "max_chamadas_llm_por_execucao: 30\n"
        "intervalo_minimo_entre_chamadas_segundos: 0\n",
        encoding="utf-8",
    )
    curriculo_path = tmp_path / "curriculo.md"
    curriculo_path.write_text("# CV\nLinux Docker", encoding="utf-8")
    saida = tmp_path / "output"
    vistas_path = tmp_path / "vistas.json"
    vistas_path.write_text("[]", encoding="utf-8")
    logs = tmp_path / "logs"

    monkeypatch.setattr(main, "CAMINHO_VISTAS_PADRAO", vistas_path)
    monkeypatch.setattr(main, "DIR_SAIDA_PADRAO", saida)
    monkeypatch.setattr(main, "DIR_LOGS_PADRAO", logs)
    monkeypatch.setattr(main, "_coletar_vagas", lambda config: [_vaga()])

    def nao_deve_chamar(*args, **kwargs):
        raise AssertionError("LLM não deve ser chamado no dry-run")

    monkeypatch.setattr(main, "avaliar_vaga", nao_deve_chamar)
    monkeypatch.setattr(main, "adaptar_curriculo", nao_deve_chamar)
    monkeypatch.setattr(main, "exportar_curriculo_docx", nao_deve_chamar)

    parser = main.montar_parser()
    args = parser.parse_args(
        [
            "--dry-run",
            "--config",
            str(config_path),
            "--curriculo",
            str(curriculo_path),
            "--max-vagas",
            "10",
        ]
    )
    codigo = main.executar(args)

    assert codigo == 0
    relatorio = saida / "relatorio.md"
    assert relatorio.exists()
    conteudo = relatorio.read_text(encoding="utf-8")
    assert "dry-run" in conteudo
    assert "DevOps Engineer" in conteudo
    # dry-run não deve marcar como vista
    assert vistas_path.read_text(encoding="utf-8") == "[]"


def test_executar_passa_niveis_do_config_ao_pre_filtro(
    monkeypatch, tmp_path: Path
) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "palavras_chave: [devops]\n"
        "nivel: [estagio, intern]\n"
        "nota_minima: 7\n"
        "max_chamadas_llm_por_execucao: 30\n"
        "intervalo_minimo_entre_chamadas_segundos: 0\n",
        encoding="utf-8",
    )
    curriculo_path = tmp_path / "curriculo.md"
    curriculo_path.write_text("# CV\nLinux", encoding="utf-8")
    vistas_path = tmp_path / "vistas.json"
    vistas_path.write_text("[]", encoding="utf-8")

    monkeypatch.setattr(main, "CAMINHO_VISTAS_PADRAO", vistas_path)
    monkeypatch.setattr(main, "DIR_SAIDA_PADRAO", tmp_path / "output")
    monkeypatch.setattr(main, "DIR_LOGS_PADRAO", tmp_path / "logs")
    monkeypatch.setattr(main, "_coletar_vagas", lambda config: [_vaga()])

    capturado: dict[str, list[str] | None] = {}

    def fake_pre_filtrar(
        vagas: list[Vaga],
        palavras_chave: list[str],
        niveis: list[str] | None = None,
    ) -> list[Vaga]:
        capturado["niveis"] = niveis
        return []

    monkeypatch.setattr(main, "pre_filtrar_vagas", fake_pre_filtrar)

    args = main.montar_parser().parse_args(
        [
            "--dry-run",
            "--config",
            str(config_path),
            "--curriculo",
            str(curriculo_path),
        ]
    )

    assert main.executar(args) == 0
    assert capturado["niveis"] == ["estagio", "intern"]


def test_resolver_modelos_por_etapa(monkeypatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "modelo-fallback")
    monkeypatch.setenv("LLM_MODEL_AVALIACAO", "gemini-3.5-flash-lite")
    monkeypatch.setenv("LLM_MODEL_ADAPTACAO", "gemini-3.8-flash")

    assert main.resolver_modelos() == (
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
    )


def test_resolver_modelos_usa_fallback(monkeypatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "modelo-unico")
    monkeypatch.setenv("LLM_MODEL_AVALIACAO", "")
    monkeypatch.setenv("LLM_MODEL_ADAPTACAO", "")

    assert main.resolver_modelos() == ("modelo-unico", "modelo-unico")


def test_executar_passa_modelos_por_etapa(monkeypatch, tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "palavras_chave: [devops]\n"
        "nota_minima: 7\n"
        "max_chamadas_llm_por_execucao: 30\n"
        "intervalo_minimo_entre_chamadas_segundos: 0\n",
        encoding="utf-8",
    )
    curriculo_path = tmp_path / "curriculo.md"
    curriculo_path.write_text("# CV\nLinux Docker", encoding="utf-8")
    saida = tmp_path / "output"
    vistas_path = tmp_path / "vistas.json"
    vistas_path.write_text("[]", encoding="utf-8")

    monkeypatch.setattr(main, "CAMINHO_VISTAS_PADRAO", vistas_path)
    monkeypatch.setattr(main, "DIR_SAIDA_PADRAO", saida)
    monkeypatch.setattr(main, "DIR_LOGS_PADRAO", tmp_path / "logs")
    monkeypatch.setattr(main, "_coletar_vagas", lambda config: [_vaga()])
    monkeypatch.setenv("LLM_MODEL", "modelo-fallback")
    monkeypatch.setenv("LLM_MODEL_AVALIACAO", "modelo-avaliacao")
    monkeypatch.setenv("LLM_MODEL_ADAPTACAO", "modelo-adaptacao")

    chamadas: dict[str, str | None] = {}

    def fake_avaliar_vaga(
        vaga,
        curriculo,
        *,
        contador_chamadas=None,
        max_chamadas=None,
        modelo=None,
    ) -> AvaliacaoVaga:
        chamadas["avaliacao"] = modelo
        return AvaliacaoVaga(
            {
                "nota": 9.0,
                "atende": ["Linux"],
                "falta": [],
                "candidatar": True,
                "motivo": "Boa aderência.",
            }
        )

    def fake_adaptar_curriculo(
        vaga,
        curriculo_base,
        avaliacao,
        *,
        contador_chamadas=None,
        max_chamadas=None,
        modelo=None,
    ) -> dict[str, object]:
        chamadas["adaptacao"] = modelo
        return {
            "curriculo_adaptado": "# CV adaptado",
            "revisar_manualmente": False,
            "afirmacoes_sem_base": [],
            "status_checagem": "ok",
        }

    def fake_exportar_curriculo_docx(vaga, curriculo_adaptado, diretorio) -> Path:
        return Path(diretorio) / "vaga.docx"

    monkeypatch.setattr(main, "avaliar_vaga", fake_avaliar_vaga)
    monkeypatch.setattr(main, "adaptar_curriculo", fake_adaptar_curriculo)
    monkeypatch.setattr(main, "exportar_curriculo_docx", fake_exportar_curriculo_docx)

    args = main.montar_parser().parse_args(
        [
            "--config",
            str(config_path),
            "--curriculo",
            str(curriculo_path),
        ]
    )

    assert main.executar(args) == 0
    assert chamadas == {
        "avaliacao": "modelo-avaliacao",
        "adaptacao": "modelo-adaptacao",
    }
