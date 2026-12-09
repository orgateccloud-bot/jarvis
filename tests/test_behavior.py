import sqlite3
from datetime import datetime, timedelta
from types import SimpleNamespace

from jarvis.api.server import build_conversation
from jarvis.core.costs import CostLedger
from jarvis.core.session import SessionStore
from jarvis.tools import manifesto, registry
from tests.conftest import FakeAnthropic, text_turn, tool_turn


async def run(conv, msg, session="t"):
    return [ev async for ev in conv.turn(session, msg)]


async def test_compactacao_entra_no_custo_do_turno_e_no_teto(settings):
    compactacao = SimpleNamespace(type="compaction", input_tokens=3000, output_tokens=500,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0)
    mensagem = SimpleNamespace(type="message", model="claude-haiku-5-5", input_tokens=800, output_tokens=300,
                               cache_read_input_tokens=6000, cache_creation_input_tokens=0)
    fake = FakeAnthropic(script=[{**text_turn("Pronto."), "iterations": [compactacao, mensagem]}])
    conv = build_conversation(settings, claude_client=fake)
    evs = await run(conv, "me conta uma curiosidade")
    uso = next(e.data for e in evs if e.type == "usage")
    assert uso["entrada"] == 3800 and uso["saida"] == 800
    assert abs(uso["custo_usd"] - 0.00084) < 1e-6                # só o topo daria 0,00029
    assert abs(conv.ledger.month_total() - 0.00084) < 1e-6       # o teto mensal enxerga a compactação


def test_manifesto_lista_cada_ferramenta_e_as_que_pedem_confirmacao():
    reg = registry()
    m = manifesto(reg)
    for name in reg:
        assert f"- {name}:" in m
    assert "mover_itens" in m and "(pede confirmação)" in m


async def test_prompt_traz_manifesto_e_limites_e_compaction_em_60k(settings, fake_claude):
    conv = build_conversation(settings, claude_client=fake_claude)
    await run(conv, "me conta uma curiosidade")
    call = fake_claude.calls[0]
    assert "analisar_espaco" in call["system"]                 # manifesto gerado do registro real
    assert "NÃO consegue" in call["system"] and "sandbox" in call["system"]
    edit = call["context_management"]["edits"][0]
    assert edit == {"type": "compact_20260112", "trigger": {"type": "input_tokens", "value": 60_000}}
    assert "pano de fundo" in call["messages"][1]["content"]   # telemetria marcada como não-comentável


async def test_conversa_parada_e_arquivada_e_a_nova_comeca_vazia(settings):
    agora = [datetime(2026, 10, 26, 9, 0)]
    fake = FakeAnthropic()
    conv = build_conversation(settings, claude_client=fake)
    conv.store = SessionStore(settings.data_dir / "sessions", idle=timedelta(minutes=30), clock=lambda: agora[0])
    evs = await run(conv, "me conta uma curiosidade")
    assert evs[0].data["nova_conversa"] is False
    agora[0] += timedelta(minutes=10)
    await run(conv, "e outra?")
    assert len(fake.calls[1]["messages"]) > 2                  # mesma conversa: histórico continua
    agora[0] += timedelta(minutes=45)
    evs = await run(conv, "e mais uma?")
    assert evs[0].data["nova_conversa"] is True
    assert len(fake.calls[2]["messages"]) == 2                  # só o pedido novo + contexto atual
    arquivados = list((settings.data_dir / "sessions" / "arquivo").glob("t-*.json"))
    assert len(arquivados) == 1 and arquivados[0].stat().st_size > 100


async def test_prompt_ou_ferramentas_mudaram_comeca_conversa_nova(settings):
    # Fable 5.2: pensamento retomado com outro prefixo (sistema/ferramentas) dá 400; a conversa velha vai ao arquivo
    fake = FakeAnthropic()
    conv = build_conversation(settings, claude_client=fake)
    evs = await run(conv, "me conta uma curiosidade")
    assert evs[0].data["nova_conversa"] is False
    await run(conv, "e outra?")
    assert len(fake.calls[1]["messages"]) > 2                  # mesmo prefixo: histórico continua
    conv.assinatura = "outra-versao-do-jarvis"
    evs = await run(conv, "e mais uma?")
    assert evs[0].data["nova_conversa"] is True
    assert len(fake.calls[2]["messages"]) == 2
    assert list((settings.data_dir / "sessions" / "arquivo").glob("t-*.json"))
    await run(conv, "e a última?")
    assert len(fake.calls[3]["messages"]) > 2                  # assinatura nova gravada: não arquiva de novo


def test_assinatura_do_prefixo_muda_com_o_sistema_e_com_as_ferramentas(settings, fake_claude):
    a = build_conversation(settings, claude_client=fake_claude)
    b = build_conversation(settings, claude_client=fake_claude)
    assert a.assinatura == b.assinatura                        # determinística entre processos
    b.claude.system += " (mudou)"
    assert b._assinatura_do_prefixo() != a.assinatura
    b.claude.system = a.claude.system
    b.tools = dict(list(a.tools.items())[1:])
    assert b._assinatura_do_prefixo() != a.assinatura


def test_sessao_antiga_sem_marca_de_prefixo_e_arquivada_uma_vez(tmp_path):
    store = SessionStore(tmp_path)
    store.history("hud").append({"role": "user", "content": "oi"})
    store.save("hud")
    assert store.rollover_if_prefixo_mudou("hud", "abc") is True
    assert store.history("hud") == []
    store.history("hud").append({"role": "user", "content": "oi de novo"})
    assert store.rollover_if_prefixo_mudou("hud", "abc") is False
    assert SessionStore(tmp_path).rollover_if_prefixo_mudou("vazia", "abc") is False


async def test_mensagens_de_sistema_so_onde_a_api_aceita(settings):
    # regra da API: role "system" no meio da conversa vem logo depois de um user e é a última ou seguida de assistant
    fake = FakeAnthropic(script=[tool_turn("custos", {}), text_turn("Gastou pouco."), text_turn("Ok.")])
    conv = build_conversation(settings, claude_client=fake)
    await run(conv, "quanto gastei?")
    await run(conv, "e agora?")
    assert len(fake.calls) == 3
    for call in fake.calls:
        msgs = call["messages"]
        posicoes = [i for i, m in enumerate(msgs) if m["role"] == "system"]
        assert posicoes                                         # a nota de contexto vai em todo pedido
        for i in posicoes:
            assert i > 0 and msgs[i - 1]["role"] == "user"
            assert i == len(msgs) - 1 or msgs[i + 1]["role"] == "assistant"


def test_migracao_do_preco_do_sonnet_roda_uma_vez(tmp_path):
    db = tmp_path / "j.db"
    with sqlite3.connect(db) as c:
        c.execute("""CREATE TABLE usage (at TEXT, session_id TEXT, model TEXT, route TEXT, input_tokens INTEGER,
                     output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER, cost_usd REAL)""")
        c.execute("INSERT INTO usage VALUES ('2026-10-24T10:00','s','claude-sonnet-5-5','media',0,0,1000000,0,0.30)")
        c.execute("INSERT INTO usage VALUES ('2026-10-24T10:00','s','claude-haiku-5-5','simples',0,0,1000000,0,0.01)")
    CostLedger(db, 15)
    CostLedger(db, 15)                                          # segunda abertura não desconta de novo
    with sqlite3.connect(db) as c:
        custos = dict(c.execute("SELECT model, cost_usd FROM usage").fetchall())
        versao = c.execute("PRAGMA user_version").fetchone()[0]
    assert abs(custos["claude-sonnet-5-5"] - 0.20) < 1e-9 and custos["claude-haiku-5-5"] == 0.01 and versao == 1


async def test_teto_atingido_no_meio_do_turno_para_antes_do_proximo_passo(settings):
    """O teto vale a cada chamada: se o 1º passo estoura, não há 2º passo (nem ferramenta nova)."""
    cara = SimpleNamespace(type="message", model="claude-haiku-5-5", input_tokens=1000, output_tokens=40_000_000,
                           cache_read_input_tokens=0, cache_creation_input_tokens=0)
    fake = FakeAnthropic(script=[{**tool_turn("custos", {}), "iterations": [cara]}, text_turn("não devia chegar")])
    conv = build_conversation(settings, claude_client=fake)
    evs = await run(conv, "quanto gastei?")
    assert len(fake.calls) == 1                                    # sem 2ª chamada depois do teto
    textos = "".join(e.data for e in evs if e.type == "text")
    assert "teto mensal" in textos and "não devia chegar" not in textos
    hist = conv.store.history("t")
    assert hist[-1]["role"] == "assistant"                        # histórico fecha de forma válida
    assert [m["role"] for m in hist[-2:]] == ["user", "assistant"]  # tool_result antes do aviso
    assert next(e.data for e in evs if e.type == "usage")["estado_orcamento"] == "teto"


async def test_turno_normal_continua_depois_da_ferramenta(settings):
    fake = FakeAnthropic(script=[tool_turn("custos", {}), text_turn("Gastou pouco.")])
    conv = build_conversation(settings, claude_client=fake)
    evs = await run(conv, "quanto gastei?")
    assert len(fake.calls) == 2 and "Gastou pouco." in "".join(e.data for e in evs if e.type == "text")
