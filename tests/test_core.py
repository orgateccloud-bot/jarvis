from datetime import datetime
from types import SimpleNamespace

from jarvis.core.audit import AuditChain
from jarvis.core.contracts import AgentResult, BudgetState, Route, UsageRecord
from jarvis.core.costs import CostLedger, price_usage, tentativas_cobradas
from jarvis.core.privacy import anonimizar_contato, anonimizar_cpf, pseudonimizar_nome, sanitizar
from jarvis.core.router import Tiers, decide, strip_force


# ── privacidade ──────────────────────────────────────────────
def test_cpf_mascarado_com_e_sem_pontuacao():
    assert anonimizar_cpf("cpf 123.456.789-09 e 12345678909") == "cpf ***.***.***-** e ***.***.***-**"


def test_cnpj_mascarado_antes_do_cpf():
    out = sanitizar("Banco 60.746.948/0001-12")
    assert "60.746" not in out and "**.***.***/****-**" in out


def test_cnpj_alfanumerico_mascarado_em_qualquer_formato():
    assert sanitizar("novo 12.ABC.345/01DE-35") == "novo **.***.***/****-**"
    assert sanitizar("cru 12ABC34501DE35 fim") == "cru **.***.***/****-** fim"
    assert sanitizar("minusculo 12abc34501de35") == "minusculo **.***.***/****-**"


def test_palavra_com_cara_de_cnpj_alfanumerico_fica():
    # 14 caracteres terminados em 2 dígitos, sem o formato completo e com dígito verificador errado
    for texto in ("organizacoes26", "organizacoes-26", "12ABC34501DE36"):
        assert sanitizar(texto) == texto


def test_email_e_telefone_formatado_mascarados():
    assert sanitizar("fale com ana.souza+nf@orgatec.com.br.") == "fale com ***@***."
    assert sanitizar("zap (62) 99999-8888") == "zap (**) *****-****"
    assert sanitizar("fixo 62 3333-4444 ou +5562999998888") == "fixo (**) *****-**** ou (**) *****-****"
    assert sanitizar("ligue (62) 99999-8888.") == "ligue (**) *****-****."  # o ponto final não protege o número


def test_numero_sem_cara_de_telefone_ou_email_fica():
    for texto in ("protocolo 6233334444", "2026-11-02", "processo 1078499-98.2025.8.26.0100",
                  "R$ 1.234.567,89", "CEP 74000-000", "react@18.3.1", "vigencia 2025-2026", "02/11 2025-2026"):
        assert sanitizar(texto) == texto


def test_anonimizar_contato_pega_tambem_numero_puro():
    assert anonimizar_contato("fixo 6233334444, a@b.com") == "fixo (**) *****-****, ***@***"


def test_nome_inteiro_nao_pega_pedaco_de_palavra():
    assert "Anabela" in sanitizar("Ana e Anabela", nomes=["Ana"], salt="s", inteiras=True)


def test_nome_pseudonimizado_deterministico():
    a = pseudonimizar_nome("Fulano de Tal", "s")
    assert a == pseudonimizar_nome("Fulano de Tal", "s") and a.startswith("PESSOA_")
    assert "Fulano" not in sanitizar("falei com fulano de tal", nomes=["Fulano de Tal"], salt="s")


# ── roteador ─────────────────────────────────────────────────
def test_trivial_vai_para_local():
    assert decide("Bom dia!", BudgetState.NORMAL).route is Route.LOCAL
    assert decide("quanto de RAM estou usando?", BudgetState.NORMAL).route is Route.LOCAL


def test_conversa_simples_vai_para_haiku():
    d = decide("me conta uma curiosidade sobre buracos negros", BudgetState.NORMAL)
    assert d.route is Route.SIMPLE and d.model == "claude-haiku-5-5" and d.effort == "low"


def test_tarefa_intermediaria_vai_para_sonnet():
    d = decide("resuma este parágrafo em duas linhas", BudgetState.NORMAL)
    assert d.route is Route.MEDIUM and d.model == "claude-sonnet-5-5" and d.effort == "high"


def test_tarefa_complexa_vai_para_opus_com_esforco_xhigh():
    d = decide("explique de forma detalhada como funciona o DNS", BudgetState.NORMAL)   # pontuação 3
    assert d.route is Route.COMPLEX and d.model == "claude-opus-5-5" and d.effort == "xhigh"


def test_topo_da_complexidade_vai_para_o_fable():
    pedido = "analise os prós e contras de migrar meu banco para Postgres e planeje a estratégia"
    d = decide(pedido, BudgetState.NORMAL)
    assert d.route is Route.FABLE and d.model == "claude-fable-5-2" and d.effort == "high"
    texto = "revise:\n```python\nx = 1\n```\n" + "a" * 500
    assert decide(texto, BudgetState.NORMAL).route is Route.FABLE
    # limiar configurável (JARVIS_FABLE_PONTOS): mais alto, o mesmo pedido fica no Opus
    assert decide(pedido, BudgetState.NORMAL, Tiers(fable_pontos=99)).route is Route.COMPLEX


def test_prefixo_fable_forca_a_camada_e_e_removido():
    d = decide("/fable oi", BudgetState.NORMAL)
    assert d.route is Route.FABLE and d.model == "claude-fable-5-2"
    assert decide("/fable revise isto", BudgetState.ECONOMY).route is Route.COMPLEX  # economia: vai ao Opus
    assert strip_force("/fable  qual o melhor caminho?") == "qual o melhor caminho?"


def test_prefixo_forca_camada_e_e_removido():
    assert decide("/opus oi", BudgetState.NORMAL).route is Route.COMPLEX
    assert decide("/haiku planeje a estratégia fiscal", BudgetState.NORMAL).route is Route.SIMPLE
    assert decide("pense bem: qual o melhor caminho?", BudgetState.NORMAL).route is Route.COMPLEX
    assert strip_force("/opus  qual o melhor caminho?") == "qual o melhor caminho?"


def test_modelos_configuraveis():
    d = decide("me conta uma piada", BudgetState.NORMAL, Tiers(simple="claude-sonnet-5-5"))
    assert d.model == "claude-sonnet-5-5"


def test_economia_desce_uma_camada_e_teto_forca_local():
    d = decide("analise e planeje a estratégia", BudgetState.ECONOMY)   # iria ao Fable: desce para o Opus
    assert d.route is Route.COMPLEX and d.effort == "low"
    d = decide("explique de forma detalhada o DNS", BudgetState.ECONOMY)   # iria ao Opus: desce para o Sonnet
    assert d.route is Route.MEDIUM and d.effort == "low"
    assert decide("/opus analise", BudgetState.ECONOMY).route is Route.MEDIUM   # forçado também desce
    d = decide("/fable analise", BudgetState.ECONOMY)
    assert d.route is Route.COMPLEX and d.effort == "low" and "desceu uma camada" in d.reason
    assert decide("/haiku oi", BudgetState.ECONOMY).route is Route.SIMPLE      # não há camada abaixo
    assert decide("/sonnet qual a alíquota do ICMS?", BudgetState.ECONOMY).route is Route.MEDIUM  # área fiscal
    assert decide("/fable analise", BudgetState.NORMAL).route is Route.FABLE   # fora da economia, vale o pedido
    assert decide("analise isso", BudgetState.CAP_REACHED).route is Route.LOCAL


# ── custos ───────────────────────────────────────────────────
def test_preco_por_camada_turno_tipico():
    # 800 entrada + 300 saída + 6000 cache read
    assert abs(price_usage("claude-opus-5-5", 800, 300, 6000, 0) - 0.0104) < 1e-6
    assert abs(price_usage("claude-sonnet-5-5", 800, 300, 6000, 0) - 0.0052) < 1e-6  # leitura de cache US$ 0,10
    assert abs(price_usage("claude-haiku-5-5", 800, 300, 6000, 0) - 0.00029) < 1e-6


def test_haiku_prompt_longo_usa_segunda_tabela():
    assert price_usage("claude-haiku-5-5", 120_000, 0, 0, 0) == 0.06


def _iteracao(tipo, modelo=None, entrada=0, saida=0):
    campos = {"model": modelo} if modelo else {}  # a compactação não traz o campo `model`
    return SimpleNamespace(type=tipo, input_tokens=entrada, output_tokens=saida, cache_read_input_tokens=0,
                           cache_creation_input_tokens=0, **campos)


def _usage(entrada, saida, iteracoes=None):
    return SimpleNamespace(input_tokens=entrada, output_tokens=saida, cache_read_input_tokens=None,
                           cache_creation_input_tokens=0, iterations=iteracoes)


def test_sem_iteracoes_valem_os_campos_do_topo():
    assert tentativas_cobradas(_usage(800, 300), "claude-opus-5-5", "claude-opus-5-5") == [
        ("claude-opus-5-5", 800, 300, 0, 0)]


def test_compactacao_fica_fora_do_topo_e_e_cobrada_no_modelo_pedido():
    u = _usage(800, 300, [_iteracao("compaction", entrada=3000, saida=500),
                          _iteracao("message", "claude-sonnet-5-5", 800, 300)])
    tentativas = tentativas_cobradas(u, "claude-sonnet-5-5", "claude-sonnet-5-5")
    assert tentativas[0] == ("claude-sonnet-5-5", 3000, 500, 0, 0)
    assert abs(sum(price_usage(*t) for t in tentativas) - 0.0156) < 1e-6  # só o topo daria 0,0046


def test_fallback_cobra_cada_tentativa_no_preco_do_seu_modelo():
    u = _usage(412, 264, [_iteracao("message", "claude-fable-5-1", 412, 100),
                          _iteracao("fallback_message", "claude-opus-5-5", 412, 264)])
    tentativas = tentativas_cobradas(u, "claude-fable-5-1", "claude-opus-5-5")
    assert [t[0] for t in tentativas] == ["claude-fable-5-1", "claude-opus-5-5"]
    assert abs(sum(price_usage(*t) for t in tentativas) - 0.016048) < 1e-6  # só o topo daria 0,006928


def test_tabela_de_prompt_longo_do_haiku_vale_por_tentativa():
    u = _usage(60_000, 0, [_iteracao("compaction", entrada=60_000), _iteracao("message", "claude-haiku-5-5", 60_000)])
    tentativas = tentativas_cobradas(u, "claude-haiku-5-5", "claude-haiku-5-5")
    assert abs(sum(price_usage(*t) for t in tentativas) - 0.012) < 1e-6  # juntas passariam de 100 mil: 0,06


def test_estados_do_orcamento(tmp_path):
    ledger = CostLedger(tmp_path / "j.db", monthly_budget_usd=1.0)

    def rec(c):
        return UsageRecord(session_id="s", model="claude-opus-5-5", route=Route.SIMPLE, cost_usd=c)

    assert ledger.state() is BudgetState.NORMAL
    ledger.record(rec(0.85))
    assert ledger.state() is BudgetState.ECONOMY
    ledger.record(rec(0.20))
    assert ledger.state() is BudgetState.CAP_REACHED
    assert ledger.state(datetime(1999, 1, 1)) is BudgetState.NORMAL  # mês diferente zera


# ── audit ────────────────────────────────────────────────────
def test_cadeia_de_audit_detecta_adulteracao(tmp_path):
    path = tmp_path / "audit.jsonl"
    chain = AuditChain(path)
    r1 = chain.seal(AgentResult(session_id="s", route=Route.SIMPLE, model="m", text="a"))
    r2 = chain.seal(AgentResult(session_id="s", route=Route.SIMPLE, model="m", text="b"))
    assert r1.audit_hash != r2.audit_hash and chain.verify()
    assert AuditChain(path)._last == r2.audit_hash  # retoma a cadeia após reinício
    path.write_text(path.read_text(encoding="utf-8").replace('"text": "a"', '"text": "x"'), encoding="utf-8")
    assert not AuditChain(path).verify()


def test_preco_do_fable():
    # oficial: US$ 10 entrada, 50 saída, 0,25 leitura de cache, 12,50 escrita (5 min)
    # 800×10 + 300×50 + 6000×0,25 + 1000×12,50 = 37.000 / 1e6
    assert abs(price_usage("claude-fable-5-1", 800, 300, 6000, 1000) - 0.037) < 1e-6
    # Fable 5.2 (atual): US$ 8, 40, 0,20 e 10 → 800×8 + 300×40 + 6000×0,20 + 1000×10 = 29.600 / 1e6
    assert abs(price_usage("claude-fable-5-2", 800, 300, 6000, 1000) - 0.0296) < 1e-6


def test_telemetria_por_modelo_projecao_e_fatia_do_fable(tmp_path):
    ledger = CostLedger(tmp_path / "j.db", monthly_budget_usd=15.0)
    dia10 = datetime(2026, 10, 10, 12, 0)
    for model, route, custo, n in (("claude-haiku-5-5", Route.SIMPLE, 0.002, 10), ("claude-opus-5-5", Route.COMPLEX, 0.07, 9),
                                   ("claude-fable-5-1", Route.FABLE, 0.17, 1)):
        for _ in range(n):
            ledger.record(UsageRecord(at=dia10, session_id="s", model=model, route=route, cost_usd=custo))
    t = ledger.telemetry(now=dia10)
    assert [m["modelo"] for m in t["por_modelo"]] == ["claude-opus-5-5", "claude-fable-5-1", "claude-haiku-5-5"]
    opus = t["por_modelo"][0]
    assert opus["requisicoes"] == 9 and opus["custo_usd"] == 0.63 and opus["media_usd"] == 0.07
    assert opus["fatia_req_pct"] == 45.0 and opus["fatia_custo_pct"] == round(100 * 0.63 / 0.82, 1)
    assert t["fable"] == {"fatia_req_pct": 5.0, "meta_pct": 5.0, "custo_usd": 0.17}
    assert t["projecao_mes_usd"] == round(0.82 / 10 * 31, 2)                  # ritmo de 10 dias levado a 31
    assert CostLedger(tmp_path / "vazio.db", 15.0).telemetry(now=dia10)["por_modelo"] == []
