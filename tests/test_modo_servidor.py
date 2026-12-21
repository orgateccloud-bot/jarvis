"""Modo servidor (JARVIS_MODO=servidor): login com senha + TOTP, sessão em cookie e nada do PC na VM."""

import time

import pytest
from fastapi.testclient import TestClient

from jarvis.api import login
from jarvis.api.login import COOKIE, Portaria, codigo_totp, conferir_senha, gerar_hash, gerar_segredo_totp
from jarvis.api.server import build_conversation, create_app

SENHA = "senha-de-teste-longa"
HASH = gerar_hash(SENHA)
SEGREDO = gerar_segredo_totp()
ORIGEM = {"Origin": "https://testserver"}
FERRAMENTAS_DO_PC = {"hardware_info", "comando_seguro", "status_sistema", "processos_pesados", "encerrar_processo",
                     "listar_pasta", "ler_arquivo", "buscar_arquivos", "analisar_espaco", "mover_itens",
                     "desfazer_movimento", "enviar_para_lixeira", "abrir_configuracao"}


def _codigo(delta: int = 0) -> str:
    return codigo_totp(SEGREDO, int(time.time() // login.PASSO_S) + delta)


@pytest.fixture
def servidor(settings, monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_SENHA_HASH", HASH)
    monkeypatch.setenv("JARVIS_TOTP_SEGREDO", SEGREDO)
    return settings.model_copy(update={"modo": "servidor"})


@pytest.fixture
def hud(tmp_path):
    pasta = tmp_path / "hud"
    pasta.mkdir()
    (pasta / "index.html").write_text("<html><head><title>JARVIS</title></head><body></body></html>", encoding="utf-8")
    return pasta


def _client(s, fake, hud_dir) -> TestClient:
    conv = build_conversation(s, claude_client=fake)
    # https: o cookie __Host- é Secure e o cliente só o devolve numa conexão segura, como o navegador atrás do Caddy
    return TestClient(create_app(s, conversation=conv, hud_dir=hud_dir, proactive=False), base_url="https://testserver")


def _entrar(client, senha=SENHA, codigo=None, headers=ORIGEM):
    return client.post("/login", data={"senha": senha, "codigo": codigo or _codigo()}, headers=headers,
                       follow_redirects=False)


def test_sem_senha_ou_totp_nao_sobe(settings, monkeypatch, fake_claude, hud):
    monkeypatch.delenv("JARVIS_SENHA_HASH", raising=False)
    monkeypatch.delenv("JARVIS_TOTP_SEGREDO", raising=False)
    s = settings.model_copy(update={"modo": "servidor"})
    with pytest.raises(RuntimeError, match="JARVIS_SENHA_HASH"):
        create_app(s, conversation=build_conversation(s, claude_client=fake_claude), hud_dir=hud)


def test_sem_sessao_nada_abre_e_o_token_nao_vale(servidor, fake_claude, hud):
    client = _client(servidor, fake_claude, hud)
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert client.get("/costs").status_code == 401
    assert client.get("/costs", headers={"Authorization": "Bearer token-de-teste"}).status_code == 401
    assert client.post("/chat/stream", json={"message": "oi"}, headers=ORIGEM).status_code == 401
    assert client.get("/health").json() == {"status": "online"}
    pagina = client.get("/login")
    assert pagina.status_code == 200 and 'name="codigo"' in pagina.text
    assert "token-de-teste" not in pagina.text


def test_login_certo_abre_sessao_com_cookie_seguro(servidor, fake_claude, hud):
    client = _client(servidor, fake_claude, hud)
    r = _entrar(client)
    assert r.status_code == 303 and r.headers["location"] == "/"
    cookie = r.headers["set-cookie"].lower()
    assert cookie.startswith(COOKIE.lower() + "=")
    assert all(f in cookie for f in ("httponly", "secure", "samesite=strict", "path=/"))
    assert client.get("/costs").status_code == 200
    pagina = client.get("/")
    assert "window.__JARVIS_SERVIDOR__=true" in pagina.text
    assert "__JARVIS_TOKEN__" not in pagina.text and "token-de-teste" not in pagina.text
    saude = client.get("/health").json()
    assert saude["capacidades"]["sistema"] is False and "modelos" in saude
    assert client.get("/system/status").status_code == 404


def test_senha_ou_codigo_errado_recusa_sem_dizer_qual(servidor, fake_claude, hud):
    client = _client(servidor, fake_claude, hud)
    errada = _entrar(client, senha="outra-senha-qualquer")
    codigo_errado = _entrar(client, codigo="000000" if _codigo() != "000000" else "111111")
    for r in (errada, codigo_errado):
        assert r.status_code == 401 and "Senha ou código incorretos." in r.text
        assert "set-cookie" not in r.headers
    assert client.get("/costs").status_code == 401


def test_codigo_aceito_nao_vale_de_novo(servidor, fake_claude, hud):
    client = _client(servidor, fake_claude, hud)
    codigo = _codigo()
    assert _entrar(client, codigo=codigo).status_code == 303
    outro = TestClient(client.app, base_url="https://testserver")
    assert _entrar(outro, codigo=codigo).status_code == 401


def test_post_sem_origem_da_propria_pagina_e_recusado(servidor, fake_claude, hud):
    client = _client(servidor, fake_claude, hud)
    assert _entrar(client, headers={}).status_code == 403
    assert _entrar(client, headers={"Origin": "https://site-malicioso.example"}).status_code == 403
    assert _entrar(client).status_code == 303
    assert client.post("/chat/stream", json={"message": "que horas são"}).status_code == 403
    r = client.post("/chat/stream", json={"message": "que horas são"}, headers=ORIGEM)
    assert r.status_code == 200


def test_cinco_erros_bloqueiam_ate_o_login_certo(servidor, fake_claude, hud):
    client = _client(servidor, fake_claude, hud)
    for _ in range(login.MAX_POR_ORIGEM):
        assert _entrar(client, senha="errada-errada-errada").status_code == 401
    r = _entrar(client)
    assert r.status_code == 429 and "set-cookie" not in r.headers


def test_logout_encerra_a_sessao(servidor, fake_claude, hud):
    client = _client(servidor, fake_claude, hud)
    _entrar(client)
    sid = client.cookies.get(COOKIE)
    assert sid and client.post("/logout", headers=ORIGEM, follow_redirects=False).status_code == 303
    client.cookies.clear()
    assert client.get("/costs", headers={"Cookie": f"{COOKIE}={sid}"}).status_code == 401


def test_servidor_nao_tem_ferramentas_do_pc(servidor, fake_claude):
    conv = build_conversation(servidor, claude_client=fake_claude)
    nomes = set(conv.tools)
    assert not nomes & FERRAMENTAS_DO_PC
    assert not any(n.startswith(("abrir_", "listar_programas")) for n in nomes)
    assert {"memory", "criar_lembrete"} <= nomes
    assert "Não leio o PC daqui" in conv.rules.answer("como está a cpu?")


def test_modo_local_continua_com_as_ferramentas_do_pc(settings, fake_claude):
    nomes = set(build_conversation(settings, claude_client=fake_claude).tools)
    assert nomes & FERRAMENTAS_DO_PC


# ── Portaria, sem a API ──────────────────────────────────────────────────────────────────────────────────────────
def test_hash_da_senha_confere_e_recusa_formato_estranho():
    assert conferir_senha(SENHA, HASH)
    assert not conferir_senha("outra", HASH)
    for ruim in ("", "texto", "md5:1:2:3:4:5", "scrypt:x:8:1:aa:bb"):
        assert not conferir_senha(SENHA, ruim)
    assert "$" not in HASH   # o docker compose leria "$" como variável


def test_sessao_expira_e_codigo_vizinho_vale():
    agora = [1_000_000.0]
    p = Portaria(HASH, SEGREDO, relogio=lambda: agora[0])
    passo = int(agora[0] // login.PASSO_S)
    status, sid = p.entrar("1.2.3.4", SENHA, codigo_totp(SEGREDO, passo - 1))
    assert status == "ok" and p.valida(sid)
    agora[0] += login.SESSAO_S + 1
    assert not p.valida(sid)


def test_origem_so_le_o_encaminhado_do_proxy_confiavel():
    p = Portaria(HASH, SEGREDO, proxies=["172.30.0.10/32"])
    assert p.origem("172.30.0.10", "203.0.113.5, 198.51.100.7") == "198.51.100.7"
    assert p.origem("10.0.0.9", "203.0.113.5") == "10.0.0.9"
    assert Portaria(HASH, SEGREDO).origem("172.30.0.10", "203.0.113.5") == "172.30.0.10"


def test_bloqueio_global_vale_para_qualquer_origem():
    p = Portaria(HASH, SEGREDO)
    for i in range(login.MAX_GLOBAL):
        p.entrar(f"10.0.{i}.1", "errada", "000000")
    assert p.bloqueado("192.0.2.1")


def test_segredo_totp_invalido_falha_ao_subir():
    with pytest.raises(ValueError):
        Portaria(HASH, "isto-nao-e-base32!")
