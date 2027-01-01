"""Busca HTTP do painel: a verificação TLS fica ligada e soma os raízes do certifi aos do sistema."""

import ssl

import certifi

from jarvis.painel import http


def test_contexto_verifica_e_inclui_o_certifi(monkeypatch):
    http.contexto_ssl.cache_clear()
    carregados = []
    original = ssl.SSLContext.load_verify_locations
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations",
                        lambda self, *a, **k: (carregados.append(k.get("cafile")), original(self, *a, **k))[1])
    ctx = http.contexto_ssl()
    http.contexto_ssl.cache_clear()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    assert certifi.where() in carregados


def test_sem_certifi_fica_o_repositorio_do_sistema(monkeypatch):
    import builtins

    real = builtins.__import__
    monkeypatch.setattr(builtins, "__import__",
                        lambda nome, *a, **k: (_ for _ in ()).throw(ImportError(nome)) if nome == "certifi"
                        else real(nome, *a, **k))
    http.contexto_ssl.cache_clear()
    ctx = http.contexto_ssl()
    http.contexto_ssl.cache_clear()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname


def test_buscar_usa_o_contexto(monkeypatch):
    visto = {}

    class Resposta:
        headers = type("H", (), {"get_content_charset": staticmethod(lambda: "utf-8")})()

        def read(self, n):
            return b"ok"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def abrir(req, timeout, context):
        visto["context"] = context
        return Resposta()

    monkeypatch.setattr(http.urllib.request, "urlopen", abrir)
    assert http.buscar("https://exemplo.gov.br/") == "ok"
    assert visto["context"] is http.contexto_ssl()
