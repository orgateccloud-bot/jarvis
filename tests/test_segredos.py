"""Segredos nunca chegam ao modelo: .env, dados/ (token e salt), chaves e .git, mesmo dentro das pastas permitidas."""

import json

import pytest

from jarvis.perfil import pastas_de_dados
from jarvis.tools import ToolContext, ToolError
from jarvis.tools.files import BuscarParams, CaminhoParams, buscar_arquivos, ler_arquivo, listar_pasta


@pytest.fixture
def ctx(tmp_path):
    """Projeto falso como raiz permitida, igual ao padrão sem JARVIS_PASTAS."""
    proj = tmp_path / "jarvis"
    dados = proj / "dados"
    (proj / ".git").mkdir(parents=True)
    dados.mkdir()
    (proj / ".env").write_text("ANTHROPIC_API_KEY=sk-ant-falsa", encoding="utf-8")
    (proj / ".env.local").write_text("X=1", encoding="utf-8")
    (proj / ".env.example").write_text("ANTHROPIC_API_KEY=", encoding="utf-8")
    (proj / "servidor.key").write_text("chave", encoding="utf-8")
    (proj / ".git" / "config").write_text("[core]", encoding="utf-8")
    (proj / "README.md").write_text("ok", encoding="utf-8")
    (dados / ".token").write_text("token-secreto", encoding="utf-8")
    (dados / "notas.txt").write_text("interno", encoding="utf-8")
    (proj / "sub").mkdir()
    (proj / "sub" / ".env").write_text("SEGREDO=1", encoding="utf-8")
    return ToolContext(roots=[proj.resolve()], ledger=None, reminders=None, home=tmp_path / "home",
                       bloqueadas=[dados])


@pytest.mark.parametrize("caminho", [".env", ".env.local", "sub/.env", "servidor.key", ".git/config",
                                     "dados/.token", "dados/notas.txt", "dados"])
def test_ler_e_listar_segredo_e_recusado(ctx, caminho):
    alvo = str(ctx.roots[0] / caminho)
    with pytest.raises(ToolError, match="segredos"):
        ler_arquivo(CaminhoParams(caminho=alvo), ctx)
    with pytest.raises(ToolError):
        listar_pasta(CaminhoParams(caminho=alvo), ctx)


def test_caminho_relativo_ao_segredo_tambem_e_recusado(ctx):
    with pytest.raises(ToolError, match="segredos"):
        ler_arquivo(CaminhoParams(caminho=".env"), ctx)


def test_modelo_de_env_e_arquivos_comuns_continuam_legiveis(ctx):
    assert "ANTHROPIC_API_KEY=" in ler_arquivo(CaminhoParams(caminho=str(ctx.roots[0] / ".env.example")), ctx)
    assert "ok" in ler_arquivo(CaminhoParams(caminho=str(ctx.roots[0] / "README.md")), ctx)


def test_listagem_esconde_segredos(ctx):
    nomes = {i["nome"] for i in json.loads(listar_pasta(CaminhoParams(caminho=str(ctx.roots[0])), ctx))["itens"]}
    assert nomes == {".env.example", "README.md", "sub"}


@pytest.mark.parametrize("padrao", ["*.env", ".env*", "*.key", "*token*", "*"])
def test_busca_nao_devolve_segredos(ctx, padrao):
    achados = json.loads(buscar_arquivos(BuscarParams(pasta=str(ctx.roots[0]), padrao=padrao), ctx))["achados"]
    proibidos = {".env", ".env.local", "servidor.key", ".token", "notas.txt", "config"}
    assert not {a.replace("\\", "/").rsplit("/", 1)[-1] for a in achados} & proibidos


@pytest.mark.parametrize("nome", ["tributario.env", "trilhum.env", "IURIS.ENV", "tributario.env.bak"])
def test_env_de_perfil_e_recusado(ctx, nome):
    perfis = ctx.roots[0] / "config" / "perfis"
    perfis.mkdir(parents=True)
    (perfis / nome).write_text("ANTHROPIC_API_KEY=sk-ant-falsa", encoding="utf-8")
    (perfis / "tributario.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ToolError, match="guarda segredos"):
        ler_arquivo(CaminhoParams(caminho=str(perfis / nome)), ctx)
    assert nome not in str(listar_pasta(CaminhoParams(caminho=str(perfis)), ctx))
    assert ler_arquivo(CaminhoParams(caminho=str(perfis / "tributario.json")), ctx)


def test_dados_de_todos_os_perfis_entram_nas_bloqueadas(tmp_path):
    perfis = tmp_path / "config" / "perfis"
    perfis.mkdir(parents=True)
    fora = tmp_path / "antiga" / "dados"
    for p in ("principal", "tributario", "trilhum"):
        (perfis / f"{p}.json").write_text("{}", encoding="utf-8")
    (perfis / "tributario.env").write_text(f"JARVIS_DATA_DIR={fora.as_posix()}", encoding="utf-8")
    (tmp_path / "dados-antigo").mkdir()
    assert set(pastas_de_dados(tmp_path, perfis)) == {
        tmp_path / "dados", tmp_path / "dados-tributario", tmp_path / "dados-trilhum", tmp_path / "dados-antigo", fora}
