"""Motor único: perfis (config/perfis/*.json) e paridade de cada perfil com a variante que ele substitui."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from jarvis.config import Settings
from jarvis.perfil import PERFIS_DIR, Perfil, aplicar, carregar, listar, perfil_ativo
from tests.paridade.instantaneo import capturar

PARIDADE = Path(__file__).parent / "paridade"
PERFIS = ["iurisnotitia", "principal", "tributario", "trilhum"]


def _usar_perfil(monkeypatch, perfil_id: str) -> None:
    """Como o config.py faz no início do processo, mas pelo monkeypatch (o ambiente volta ao fim do teste)."""
    monkeypatch.setenv("JARVIS_PERFIL", perfil_id)
    for chave, valor in carregar(perfil_id).ambiente.items():
        monkeypatch.setenv(chave, valor)


# ---------- contrato do perfil ----------

def test_os_quatro_perfis_existem_e_sao_validos():
    assert listar() == PERFIS
    for pid in PERFIS:
        assert carregar(pid).id == pid


def test_principal_e_vazio_e_e_o_padrao(monkeypatch):
    monkeypatch.delenv("JARVIS_PERFIL", raising=False)
    assert perfil_ativo() == "principal"
    assert carregar("principal").ambiente == {}


@pytest.mark.parametrize("chave", ["JARVIS_TOKEN", "JARVIS_PII_SALT", "JARVIS_AGENTE_X_API_KEY",
                                   "JARVIS_FIREBASE_CREDENCIAIS", "JARVIS_META_TOKEN"])
def test_segredo_nao_entra_no_perfil(chave):
    with pytest.raises(ValidationError, match="segredo"):
        Perfil(id="x", descricao="x", ambiente={chave: "valor"})


def test_perfil_so_define_variaveis_do_jarvis():
    with pytest.raises(ValidationError, match="JARVIS_"):
        Perfil(id="x", descricao="x", ambiente={"PATH": "C:\\"})
    with pytest.raises(ValidationError):
        Perfil(id="x", descricao="x", extra=1)


def test_perfil_inexistente_ou_com_id_trocado_nao_sobe(tmp_path):
    with pytest.raises(ValueError, match="não existe"):
        carregar("nenhum", tmp_path)
    (tmp_path / "a.json").write_text(json.dumps({"id": "b", "descricao": "x"}), encoding="utf-8")
    with pytest.raises(ValueError, match="difere"):
        carregar("a", tmp_path)


def test_aplicar_nunca_sobrescreve_o_ambiente():
    env = {"JARVIS_PORT": "9000"}
    feitas = aplicar(carregar("tributario"), env)
    assert env["JARVIS_PORT"] == "9000" and "JARVIS_PORT" not in feitas
    assert env["JARVIS_ASSISTENTE"] == "JARVIS Tributário" and "JARVIS_ASSISTENTE" in feitas


def test_settings_le_os_padroes_do_perfil_e_o_ambiente_vence(monkeypatch, tmp_path):
    _usar_perfil(monkeypatch, "trilhum")
    s = Settings(data_dir=tmp_path)
    assert (s.perfil, s.assistente, s.port) == ("trilhum", "JARVIS-TRILHUM", 8003)
    monkeypatch.setenv("JARVIS_PORT", "8123")
    assert Settings(data_dir=tmp_path).port == 8123


def test_os_json_dos_perfis_sao_os_da_pasta_do_repositorio():
    assert PERFIS_DIR == Path(__file__).resolve().parent.parent / "config" / "perfis"


# ---------- paridade com as variantes (instantâneos de 10/12/2026) ----------

# Diferenças aceitas de propósito entre a variante e o motor único (o resto tem de bater)
ACEITAS = {
    "principal": {"rotas": set(), "ferramentas": set()},
    # o botão "Adiar" do lembrete (PR #30) chegou ao main depois de a variante parar
    "iurisnotitia": {"rotas": {"POST /lembretes/{lembrete_id}/adiar"}, "ferramentas": set()},
    "tributario": {"rotas": {"POST /lembretes/{lembrete_id}/adiar"}, "ferramentas": set()},
    "trilhum": {"rotas": {"POST /lembretes/{lembrete_id}/adiar"}, "ferramentas": set()},
}

# Perfis cujos módulos ainda não estão no main: a paridade falha até a fase indicada (strict: o xfail avisa quando passa)
PENDENTE: dict[str, str] = {}


@pytest.mark.parametrize("perfil_id", [
    pytest.param(p, marks=pytest.mark.xfail(reason=PENDENTE[p], strict=True)) if p in PENDENTE else p
    for p in PERFIS
])
def test_paridade_com_a_variante(perfil_id, monkeypatch, tmp_path):
    _usar_perfil(monkeypatch, perfil_id)
    for nome, sub in (("JARVIS_PASTAS", "pasta"), ("JARVIS_ARQUIVO", "arquivo"), ("JARVIS_CONHECIMENTO", "conhecimento")):
        (tmp_path / sub).mkdir()
        monkeypatch.setenv(nome, str(tmp_path / sub))
    monkeypatch.setenv("JARVIS_TOKEN", "token-de-teste")
    monkeypatch.setenv("JARVIS_PROATIVO", "0")
    esperado = json.loads((PARIDADE / f"{perfil_id}.json").read_text(encoding="utf-8"))
    atual = capturar(tmp_path)
    aceitas = ACEITAS.get(perfil_id, {"rotas": set(), "ferramentas": set()})

    assert atual["settings"]["assistente"] == esperado["settings"]["assistente"]
    assert set(atual["ferramentas"]) ^ set(esperado["ferramentas"]) <= aceitas["ferramentas"]
    assert set(atual["rotas"]) ^ set(esperado["rotas"]) <= aceitas["rotas"]
    web = True if esperado["web"] is None else esperado["web"]   # variante sem a chave da web = web sempre ligada
    assert (atual["web"], atual["tem_plano"], atual["tem_coach"]) == (web, esperado["tem_plano"], esperado["tem_coach"])
    if perfil_id == "principal":  # o principal é o main de hoje: nada muda, nem as definições nem o prompt
        # abrir_app lista só os programas cujo .exe existe nesta máquina (apps.py, _entrada): o hash muda de um PC
        # para outro (no CI não há nenhum), então dela vale só o nome, já conferido acima
        so_aqui = {"abrir_app"}
        assert {k: v for k, v in atual["ferramentas"].items() if k not in so_aqui} == {
            k: v for k, v in esperado["ferramentas"].items() if k not in so_aqui}
        assert atual["system_sha256_portatil"] == esperado["system_sha256_portatil"]
        assert atual["capacidades"] == esperado["capacidades"]


@pytest.mark.parametrize("perfil_id,astro", [("principal", "sol"), ("tributario", "nublado"), ("trilhum", "rochoso"),
                                            ("iurisnotitia", "gelado")])
def test_hud_do_perfil(perfil_id, astro, monkeypatch, tmp_path):
    """Os astros e as sugestões que eram constantes do HUD em cada branch (marca.js, astro.js) vêm do perfil."""
    _usar_perfil(monkeypatch, perfil_id)
    s = Settings(data_dir=tmp_path)
    assert s.astro == astro
    assert (s.sugestoes[0] == "O que eu estudo hoje?") if perfil_id == "trilhum" else s.sugestoes == []
