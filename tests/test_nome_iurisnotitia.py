"""O JARVIS-IurisNotitia se apresenta pelo nome: no prompt do Claude e na saudação falada. No motor único o nome vem do
perfil; este branch só muda o padrão da partida e do HUD para esse perfil."""

from types import SimpleNamespace

from jarvis.config import ROOT, Settings
from jarvis.core.llm import ClaudeBrain
from jarvis.perfil import carregar
from jarvis.proactive.monitors import Monitor


def test_nome_porta_e_voz_vem_do_perfil(monkeypatch, tmp_path):
    for chave, valor in carregar("iurisnotitia").ambiente.items():
        monkeypatch.setenv(chave, valor)
    s = Settings(data_dir=tmp_path)
    assert (s.assistente, s.port) == ("JARVIS-IurisNotitia", 8004)


def test_partida_e_hud_deste_branch_abrem_o_iurisnotitia():
    perfil = carregar("iurisnotitia").ambiente
    assert 'set "PERFIL=iurisnotitia"' in (ROOT / "start-jarvis.bat").read_text(encoding="ascii")
    lib = ROOT / "jarvis-hud" / "src" / "lib"
    assert f"NOME = '{perfil['JARVIS_ASSISTENTE']}'" in (lib / "marca.js").read_text(encoding="utf-8")
    assert f"ASTRO = '{perfil['JARVIS_ASTRO']}'" in (lib / "astro.js").read_text(encoding="utf-8")


def test_nome_no_prompt_e_na_saudacao():
    cerebro = ClaudeBrain(1024, "Senhor", client=object(), assistente="JARVIS-IurisNotitia")
    assert cerebro.system.startswith("Você é o JARVIS-IurisNotitia, assistente pessoal de Senhor")
    monitor = Monitor(SimpleNamespace(state=lambda: None), SimpleNamespace(pending=list), "Senhor",
                      sampler=lambda: {"disk": 10.0, "ram": 10.0}, assistente="JARVIS-IurisNotitia")
    assert "Senhor. JARVIS-IurisNotitia online." in monitor.greeting().texto
