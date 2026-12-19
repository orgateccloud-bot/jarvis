"""Busca HTTP das fontes oficiais: urllib, User-Agent identificado (nunca disfarçado), timeout e limite de tamanho."""

from __future__ import annotations

import ssl
import urllib.request
from collections.abc import Callable
from functools import cache

USER_AGENT = "JARVIS/4.0 (painel tributario; uso pessoal)"
TIMEOUT_S = 15
MAX_BYTES = 3_000_000

Fetch = Callable[[str], str]


@cache
def contexto_ssl() -> ssl.SSLContext:
    """Confia no repositório do sistema e também no pacote do certifi.

    No Windows o Python só vê os raízes que o próprio Windows já baixou, e ele baixa sob demanda (pelo navegador).
    Um portal que troca de autoridade fica recusado até alguém visitá-lo: a cgibs.gov.br, que passou à DigiCert G5,
    falhou assim em 12/2026. O certifi soma a lista da Mozilla, e a verificação continua ligada.
    """
    ctx = ssl.create_default_context()
    try:
        import certifi
    except ImportError:  # instalação sem o certifi: fica só o repositório do sistema
        return ctx
    ctx.load_verify_locations(cafile=certifi.where())
    return ctx


class FonteIndisponivel(Exception):
    """A fonte não respondeu, respondeu com erro ou mudou de formato."""


def buscar(url: str, timeout: float = TIMEOUT_S, headers: dict[str, str] | None = None) -> str:
    """Texto da página. Só https: as fontes são portais oficiais (ou o ERP, com o token no cabeçalho)."""
    if not url.startswith("https://"):
        raise FonteIndisponivel(f"só https é aceito: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "pt-BR", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=contexto_ssl()) as r:  # nosec B310 — esquema https conferido acima
            dados = r.read(MAX_BYTES + 1)
            charset = r.headers.get_content_charset() or "utf-8"
    except Exception as e:
        raise FonteIndisponivel(f"{type(e).__name__}: {e}") from e
    if len(dados) > MAX_BYTES:
        raise FonteIndisponivel(f"resposta maior que {MAX_BYTES} bytes")
    return dados.decode(charset, errors="replace")
