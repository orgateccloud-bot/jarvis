import json

import anthropic
import httpx
from fastapi.testclient import TestClient

from jarvis.api.server import build_conversation, create_app
from tests.conftest import FakeAnthropic, text_turn, tool_turn

AUTH = {"Authorization": "Bearer token-de-teste"}


def _client(settings, fake):
    conv = build_conversation(settings, claude_client=fake)
    return TestClient(create_app(settings, conversation=conv)), conv


def _events(resp) -> list[dict]:
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def test_sem_token_recebe_401(settings, fake_claude):
    client, _ = _client(settings, fake_claude)
    assert client.get("/costs").status_code == 401
    assert client.post("/chat/stream", json={"message": "oi"}).status_code == 401
    assert client.get("/health").status_code == 200


def test_documentacao_da_api_desligada(settings, fake_claude, tmp_path):
    conv = build_conversation(settings, claude_client=fake_claude)
    client = TestClient(create_app(settings, conversation=conv, hud_dir=tmp_path / "sem-hud"))
    auth = {"Authorization": f"Bearer {settings.api_token()}"}
    for rota in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(rota).status_code == 404
        assert client.get(rota, headers=auth).status_code == 404


def test_chat_stream_claude_com_pensamento_custo_e_audit(settings, fake_claude):
    client, conv = _client(settings, fake_claude)
    resp = client.post("/chat/stream", headers=AUTH, json={"message": "me fala sobre o CPF 123.456.789-09"})
    evs = _events(resp)
    types = [e["type"] for e in evs]
    assert types[0] == "route" and evs[0]["data"]["rota"] == "simples"
    assert evs[0]["data"]["modelo"] == "claude-haiku-5-5"
    assert "thinking" in types and types[-1] == "done"
    assert "".join(e["data"] for e in evs if e["type"] == "text") == "Às ordens."
    usage = next(e for e in evs if e["type"] == "usage")["data"]
    assert usage["custo_usd"] > 0 and len(usage["audit_hash"]) == 64

    call = fake_claude.calls[0]
    sent_user = call["messages"][0]["content"]
    assert "123.456" not in sent_user  # PII mascarada antes da nuvem
    assert call["messages"][1]["role"] == "system"  # contexto volátil fora do prefixo cacheado
    assert call["output_config"] == {"effort": "low"}
    assert "fallbacks" not in call and call["betas"] == ["compact-2026-01-12"]  # Haiku: sem fallback no servidor
    assert "temperature" not in call

    assert client.get("/costs", headers=AUTH).json()["turnos_claude_mes"] == 1
    assert conv.audit.verify()


def test_historico_append_only_entre_turnos(settings, fake_claude):
    client, _ = _client(settings, fake_claude)
    client.post("/chat/stream", headers=AUTH, json={"message": "me conta uma curiosidade"})
    client.post("/chat/stream", headers=AUTH, json={"message": "e outra sobre o espaço?"})
    first, second = fake_claude.calls
    assert second["messages"][: len(first["messages"])] == first["messages"]  # prefixo intacto = cache válido
    assert second["messages"][2]["role"] == "assistant"
    assert second["messages"][2]["content"][0]["type"] == "thinking"  # thinking devolvido sem alteração


def test_trivial_nao_chama_claude(settings, fake_claude):
    client, _ = _client(settings, fake_claude)
    evs = _events(client.post("/chat/stream", headers=AUTH, json={"message": "que horas são?"}))
    assert evs[0]["data"]["rota"] == "local" and fake_claude.calls == []
    assert "São" in "".join(e["data"] for e in evs if e["type"] == "text")


def test_claude_fora_do_ar_cai_para_local(settings):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    fake = FakeAnthropic(raise_exc=anthropic.APIConnectionError(request=req))
    client, _ = _client(settings, fake)
    evs = _events(client.post("/chat/stream", headers=AUTH, json={"message": "me conta uma curiosidade"}))
    types = [e["type"] for e in evs]
    assert "error" in types and types[-1] == "done"


def test_sem_credencial_cai_para_local(settings):
    fake = FakeAnthropic(raise_exc=TypeError('"Could not resolve authentication method. Expected one of api_key"'))
    client, _ = _client(settings, fake)
    evs = _events(client.post("/chat/stream", headers=AUTH, json={"message": "me conta uma curiosidade"}))
    err = next(e for e in evs if e["type"] == "error")["data"]
    assert "ANTHROPIC_API_KEY" in err and evs[-1]["type"] == "done"


def test_teto_atingido_usa_somente_local(settings, fake_claude):
    settings.monthly_budget_usd = 0.0002
    client, _ = _client(settings, fake_claude)
    client.post("/chat/stream", headers=AUTH, json={"message": "me conta uma curiosidade"})  # Haiku gasta ~US$ 0,0003
    evs = _events(client.post("/chat/stream", headers=AUTH, json={"message": "me conta outra"}))
    assert evs[0]["data"]["orcamento"] == "teto" and len(fake_claude.calls) == 1
    assert "teto mensal" in "".join(e["data"] for e in evs if e["type"] == "text")


def test_opus_e_sonnet_usam_fallback_do_servidor(settings, fake_claude):
    client, _ = _client(settings, fake_claude)
    client.post("/chat/stream", headers=AUTH, json={"message": "resuma este parágrafo"})
    client.post("/chat/stream", headers=AUTH, json={"message": "/opus planeje a estratégia"})
    sonnet, opus = fake_claude.calls
    assert sonnet["model"] == "claude-sonnet-5-5" and sonnet["output_config"] == {"effort": "high"}
    assert opus["model"] == "claude-opus-5-5" and opus["output_config"] == {"effort": "xhigh"}
    assert opus["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in opus["betas"]
    assert opus["messages"][-2]["content"] == "planeje a estratégia"  # prefixo /opus removido


def test_recusa_do_haiku_escala_para_sonnet(settings):
    fake = FakeAnthropic(stop_reason=["refusal", "end_turn"])
    client, conv = _client(settings, fake)
    evs = _events(client.post("/chat/stream", headers=AUTH, json={"message": "me conta uma curiosidade"}))
    assert [c["model"] for c in fake.calls] == ["claude-haiku-5-5", "claude-sonnet-5-5"]
    assert any(e["type"] == "aviso" and "escalando" in e["data"] for e in evs)  # aviso, não erro
    assert not any(e["type"] == "error" for e in evs)
    assert [e["data"]["rota"] for e in evs if e["type"] == "route"] == ["simples", "media"]  # o HUD vê a camada nova
    assert next(e for e in evs if e["type"] == "usage")["data"]["modelo"] == "claude-sonnet-5-5"
    assert conv.ledger.summary()["turnos_claude_mes"] == 2  # a tentativa recusada também é contabilizada


def test_mensagens_traz_so_o_texto_da_conversa(settings):
    fake = FakeAnthropic(script=[tool_turn("ferramenta_nova", {}, text="Vou ver."), text_turn("Gastou pouco.")])
    client, _ = _client(settings, fake)
    corpo = {"message": "/opus quanto gastei? meu cpf é 123.456.789-09", "session_id": "hud"}
    _events(client.post("/chat/stream", headers=AUTH, json=corpo))
    r = client.get("/sessions/hud/mensagens", headers=AUTH).json()
    assert r["total"] == 2 and r["conversa"]
    assert r["mensagens"] == [
        {"role": "user", "text": "quanto gastei? meu cpf é ***.***.***-**"},    # mascarado e sem o prefixo /opus
        {"role": "jarvis", "text": "Vou ver.\n\nGastou pouco."},                # sem nota de sistema nem ferramenta
    ]
    so_a_ultima = client.get("/sessions/hud/mensagens?limite=1", headers=AUTH).json()
    assert so_a_ultima["total"] == 2 and [m["role"] for m in so_a_ultima["mensagens"]] == ["jarvis"]


def test_mensagens_pede_token_e_limite_valido(settings, fake_claude):
    client, _ = _client(settings, fake_claude)
    assert client.get("/sessions/hud/mensagens").status_code == 401
    assert client.get("/sessions/hud/mensagens?limite=0", headers=AUTH).status_code == 422
    assert client.get("/sessions/hud/mensagens", headers=AUTH).json() == {"conversa": "", "total": 0, "mensagens": []}


def test_conversa_nova_tem_outra_identidade(settings, fake_claude):
    client, conv = _client(settings, fake_claude)
    _events(client.post("/chat/stream", headers=AUTH, json={"message": "me conta algo", "session_id": "hud"}))
    antes = client.get("/sessions/hud/mensagens", headers=AUTH).json()["conversa"]
    conv.store.nova("hud")
    _events(client.post("/chat/stream", headers=AUTH, json={"message": "outra coisa", "session_id": "hud"}))
    depois = client.get("/sessions/hud/mensagens", headers=AUTH).json()
    assert depois["conversa"] != antes and depois["total"] == 2


def test_rota_informa_a_area_da_pergunta(settings, fake_claude):
    client, _ = _client(settings, fake_claude)
    evs = _events(client.post("/chat/stream", headers=AUTH, json={"message": "qual a alíquota do ISS?"}))
    assert next(e for e in evs if e["type"] == "route")["data"]["area"] == "tributario"


def test_busca_na_web_avisa_o_inicio_antes_de_terminar(settings):
    turno = {"stop_reason": "end_turn", "content": [
        {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "dólar hoje"}},
        {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": []},
        {"type": "text", "text": "Achei."},
    ]}
    client, _ = _client(settings, FakeAnthropic(script=[turno]))
    evs = _events(client.post("/chat/stream", headers=AUTH, json={"message": "pesquise a cotação do dólar"}))
    ferramentas = [e["data"] for e in evs if e["type"] == "tool"]
    assert ferramentas[0] == {"fase": "inicio", "nome": "web_search", "resumo": "Buscando na web"}
    assert ferramentas[1]["fase"] == "fim" and "dólar hoje" in ferramentas[1]["resumo"]


def test_trivial_sem_regra_vai_para_haiku(settings, fake_claude):
    client, _ = _client(settings, fake_claude)
    evs = _events(client.post("/chat/stream", headers=AUTH, json={"message": "e aí!"}))
    assert evs[0]["data"]["modelo"] == "claude-haiku-5-5" and len(fake_claude.calls) == 1


def test_sem_nenhum_modelo_alem_do_claude():
    import importlib.util

    import jarvis.config as cfg

    assert importlib.util.find_spec("ollama") is None  # dependência removida do ambiente
    assert not any("ollama" in f for f in cfg.Settings.model_fields)


def test_fable_usa_fallback_e_web(settings, fake_claude):
    client, _ = _client(settings, fake_claude)
    client.post("/chat/stream", headers=AUTH, json={"message": "/fable revise este plano"})
    fable = fake_claude.calls[0]
    assert fable["model"] == "claude-fable-5-2" and fable["output_config"] == {"effort": "high"}
    assert fable["thinking"]["type"] == "adaptive"                     # Fable 5.x recusa disabled/budget_tokens
    assert fable["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in fable["betas"]
    assert any(t.get("name") == "web_search" for t in fable["tools"])
    assert fable["messages"][-2]["content"] == "revise este plano"     # prefixo /fable removido


def test_health_informa_nome_e_capacidades(settings, fake_claude):
    client, _ = _client(settings, fake_claude)
    h = client.get("/health").json()
    assert h["assistente"] == settings.assistente
    cap = h["capacidades"]
    assert cap["sistema"] is True and cap["painel"] is False and cap["agentes"] is False and cap["plano"] is False
    assert cap["voz"] is settings.voz_local
    assert h["hud"] == {"astro": "sol", "sugestoes": []}   # principal: o sol e as sugestões do próprio HUD


def test_nome_do_assistente_vai_ao_prompt(settings, fake_claude, monkeypatch):
    monkeypatch.setenv("JARVIS_ASSISTENTE", "JARVIS Teste")
    from jarvis.config import Settings

    s = settings.model_copy(update={"assistente": Settings().assistente})
    conv = build_conversation(s, claude_client=fake_claude)
    assert conv.claude.system.startswith("Você é o JARVIS Teste,")


def test_status_do_sistema_nao_bloqueia_o_laco(settings, fake_claude, monkeypatch):
    import psutil

    intervalos = []
    monkeypatch.setattr(psutil, "cpu_percent", lambda interval=None, **kw: intervalos.append(interval) or 0.0)
    monkeypatch.setattr(psutil, "disk_usage", lambda _: type("D", (), {"percent": 50.0})())
    client, _ = _client(settings, fake_claude)
    resp = client.get("/system/status", headers=AUTH)
    assert resp.status_code == 200 and "cpu_percent" in resp.json()
    assert intervalos and all(i is None for i in intervalos)  # interval > 0 dormiria dentro do async def
