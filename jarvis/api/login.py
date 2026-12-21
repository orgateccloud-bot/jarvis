"""Login do modo servidor (JARVIS_MODO=servidor): senha + código TOTP do celular, sessão num cookie.

No PC o HUD recebe o token na própria página, porque só um endereço local chega à API. Numa VM exposta na internet
isso não vale: quem abrir o endereço receberia o token. Ali a página não leva token nenhum; a pessoa entra com a
senha e o código de 6 dígitos do app autenticador, e as rotas aceitam só o cookie da sessão.

- Senha guardada como hash scrypt (biblioteca padrão), nunca em texto. Gere com: python -m jarvis.api.login
- Código TOTP (RFC 6238, 30 s, 6 dígitos, SHA-1, o padrão dos apps autenticadores), com tolerância de um passo e
  sem reuso: um código aceito não vale de novo.
- Cookie __Host-, HttpOnly, Secure e SameSite=Strict; sessões só em memória (reiniciar a API desloga todo mundo).
- Bloqueio: 5 tentativas erradas da mesma origem, ou 20 no total, em 15 min travam o login por 15 min.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import secrets
import struct
import time
from collections.abc import Callable
from urllib.parse import quote, urlsplit

COOKIE = "__Host-jarvis"
SESSAO_S = 12 * 3600
JANELA_S = 15 * 60
MAX_POR_ORIGEM = 5
MAX_GLOBAL = 20
MAX_SESSOES = 20
PASSO_S = 30
# scrypt com 32 MiB de memória por tentativa: caro para quem tenta adivinhar, barato para um login
_N, _R, _P = 2**15, 8, 1
_MAXMEM = 64 * 1024 * 1024


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _deb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def gerar_hash(senha: str) -> str:
    """Hash para JARVIS_SENHA_HASH. Separador ":" (o "$" seria lido como variável pelo docker compose)."""
    sal = secrets.token_bytes(16)
    h = hashlib.scrypt(senha.encode(), salt=sal, n=_N, r=_R, p=_P, maxmem=_MAXMEM, dklen=32)
    return f"scrypt:{_N}:{_R}:{_P}:{_b64(sal)}:{_b64(h)}"


def conferir_senha(senha: str, guardado: str) -> bool:
    try:
        nome, n, r, p, sal, h = guardado.split(":")
        if nome != "scrypt":
            return False
        calc = hashlib.scrypt(senha.encode(), salt=_deb64(sal), n=int(n), r=int(r), p=int(p), maxmem=_MAXMEM,
                              dklen=len(_deb64(h)))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calc, _deb64(h))


def gerar_segredo_totp() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def codigo_totp(segredo: str, passo: int) -> str:
    chave = base64.b32decode(segredo.upper() + "=" * (-len(segredo) % 8))
    mac = hmac.new(chave, struct.pack(">Q", passo), hashlib.sha1).digest()
    o = mac[-1] & 0x0F
    return f"{(struct.unpack('>I', mac[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def uri_totp(segredo: str, conta: str = "JARVIS") -> str:
    """Endereço otpauth:// que o app autenticador lê (digitado ou como QR code)."""
    return f"otpauth://totp/JARVIS:{quote(conta)}?secret={segredo}&issuer=JARVIS&digits=6&period={PASSO_S}"


def mesma_origem(origin: str | None, host: str | None) -> bool:
    """POST com cookie só vale se o navegador disser que veio da própria página (defesa contra CSRF, junto com o
    SameSite=Strict). Sem Origin, recusa: todo navegador atual manda Origin num POST."""
    if not origin or not host:
        return False
    return urlsplit(origin).netloc.lower() == host.lower()


class Portaria:
    """Confere senha + TOTP, guarda as sessões e conta as tentativas erradas."""

    def __init__(self, senha_hash: str, segredo_totp: str, proxies: list[str] | None = None,
                 relogio: Callable[[], float] = time.time):
        if not senha_hash or not segredo_totp:
            raise RuntimeError("modo servidor sem JARVIS_SENHA_HASH ou JARVIS_TOTP_SEGREDO: rode "
                               "`python -m jarvis.api.login` e ponha os dois no .env")
        codigo_totp(segredo_totp, 0)   # segredo inválido falha aqui, ao subir, e não no primeiro login
        self._hash = senha_hash
        self._totp = segredo_totp
        self._proxies = [ipaddress.ip_network(p, strict=False) for p in (proxies or [])]
        self._agora = relogio
        self._sessoes: dict[str, float] = {}
        self._falhas: dict[str, list[float]] = {}
        self._falhas_globais: list[float] = []
        self._ultimo_passo = -1

    def origem(self, ip_cliente: str | None, encaminhado: str | None) -> str:
        """IP de quem tenta entrar. Atrás do proxy confiável, o último IP do X-Forwarded-For (o que o proxy viu)."""
        ip = ip_cliente or ""
        if encaminhado and self._proxies:
            try:
                if any(ipaddress.ip_address(ip) in rede for rede in self._proxies):
                    return encaminhado.split(",")[-1].strip() or ip
            except ValueError:
                pass
        return ip

    def _podar(self, origem: str) -> None:
        limite = self._agora() - JANELA_S
        self._falhas_globais = [t for t in self._falhas_globais if t > limite]
        if origem in self._falhas:
            self._falhas[origem] = [t for t in self._falhas[origem] if t > limite]
            if not self._falhas[origem]:
                del self._falhas[origem]

    def bloqueado(self, origem: str) -> bool:
        self._podar(origem)
        return len(self._falhas.get(origem, [])) >= MAX_POR_ORIGEM or len(self._falhas_globais) >= MAX_GLOBAL

    def _passo_valido(self, codigo: str) -> int | None:
        codigo = codigo.strip().replace(" ", "")
        if len(codigo) != 6 or not codigo.isdigit():
            return None
        atual = int(self._agora() // PASSO_S)
        for passo in (atual - 1, atual, atual + 1):
            if passo > self._ultimo_passo and hmac.compare_digest(codigo_totp(self._totp, passo), codigo):
                return passo
        return None

    def entrar(self, origem: str, senha: str, codigo: str) -> tuple[str, str | None]:
        """("ok", id da sessão) | ("negado", None) | ("bloqueado", None). Não diz qual dos dois estava errado."""
        if self.bloqueado(origem):
            return "bloqueado", None
        senha_ok = conferir_senha(senha, self._hash)
        passo = self._passo_valido(codigo)
        if senha_ok and passo is not None:
            self._ultimo_passo = passo
            self._falhas.pop(origem, None)
            agora = self._agora()
            self._sessoes = {s: v for s, v in self._sessoes.items() if v > agora}
            while len(self._sessoes) >= MAX_SESSOES:   # a mais antiga sai
                self._sessoes.pop(min(self._sessoes, key=self._sessoes.__getitem__))
            sid = secrets.token_urlsafe(32)
            self._sessoes[sid] = agora + SESSAO_S
            return "ok", sid
        agora = self._agora()
        self._falhas.setdefault(origem, []).append(agora)
        self._falhas_globais.append(agora)
        return "negado", None

    def valida(self, sid: str | None) -> bool:
        if not sid:
            return False
        expira = self._sessoes.get(sid)
        if expira is None:
            return False
        if expira <= self._agora():
            self._sessoes.pop(sid, None)
            return False
        return True

    def sair(self, sid: str | None) -> None:
        if sid:
            self._sessoes.pop(sid, None)


PAGINA_LOGIN = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Entrar · JARVIS</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1220;color:#e6edf7;
font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
form{width:min(22rem,90vw);display:grid;gap:14px;padding:28px;border:1px solid #23314d;border-radius:14px;
background:#111a2e}
h1{margin:0 0 4px;font-size:22px}label{display:grid;gap:6px;font-size:14px;color:#a9b6cc}
input{font:inherit;padding:10px 12px;border-radius:8px;border:1px solid #2c3d5e;background:#0b1220;color:#e6edf7}
input:focus{outline:2px solid #4d7cff;outline-offset:1px}
button{font:inherit;font-weight:600;padding:11px;border:0;border-radius:8px;background:#4d7cff;color:#fff;cursor:pointer}
p.msg{margin:0;color:#ffb4a8;font-size:14px}
</style></head><body>
<form method="post" action="/login" autocomplete="on">
<h1>JARVIS</h1>
{mensagem}
<label>Senha<input name="senha" type="password" autocomplete="current-password" required autofocus></label>
<label>Código do app autenticador<input name="codigo" inputmode="numeric" pattern="[0-9 ]{6,7}"
autocomplete="one-time-code" required></label>
<button type="submit">Entrar</button>
</form></body></html>"""


def pagina_login(mensagem: str = "") -> str:
    """mensagem é sempre um texto fixo do servidor, nunca algo vindo da requisição."""
    return PAGINA_LOGIN.replace("{mensagem}", f'<p class="msg" role="alert">{mensagem}</p>' if mensagem else "")


def _gerar() -> None:
    """python -m jarvis.api.login: cria a senha e o segredo TOTP do modo servidor."""
    import getpass

    senha = getpass.getpass("Senha do JARVIS (mínimo 12 caracteres): ")
    if len(senha) < 12:
        raise SystemExit("senha curta: use pelo menos 12 caracteres")
    if getpass.getpass("Repita a senha: ") != senha:
        raise SystemExit("as senhas não conferem")
    segredo = gerar_segredo_totp()
    print("\nPonha no .env do servidor (o arquivo fica só na VM, com permissão 600):\n")
    print(f"JARVIS_SENHA_HASH={gerar_hash(senha)}")
    print(f"JARVIS_TOTP_SEGREDO={segredo}")
    print("\nNo app autenticador do celular, adicione uma conta com este endereço (ou digite o segredo acima):")
    print(uri_totp(segredo))


if __name__ == "__main__":
    _gerar()
