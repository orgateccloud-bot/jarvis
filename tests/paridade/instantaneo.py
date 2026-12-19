"""Instantâneo de paridade de um JARVIS: o que o motor único precisa reproduzir em cada perfil.

Os JSON desta pasta foram tirados em 10/12/2026 dos branches das variantes (tags arquivo/jarvis-<variante>-2026-12-10)
e do main (principal.json). Para tirar de novo, na raiz de um checkout, com o perfil desejado:

    JARVIS_PERFIL=tributario python -m tests.paridade.instantaneo saida.json

Não chama o Claude nem a rede: monta Settings, a conversa (cliente falso) e a API com a voz e as coletas desligadas.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import sys
import tempfile
from pathlib import Path


def _h(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def capturar(base: Path) -> dict:
    """Instantâneo do JARVIS montado com o ambiente atual; `base` é uma pasta vazia para dados e pastas de teste."""
    from fastapi.testclient import TestClient

    from jarvis.api.server import build_conversation, create_app
    from jarvis.config import Settings
    from tests.conftest import FakeAnthropic

    s = Settings(data_dir=base / "dados", monthly_budget_usd=15.0, pii_salt="salt-teste")
    s.data_dir.mkdir(parents=True, exist_ok=True)
    conv = build_conversation(s, claude_client=FakeAnthropic())
    aceita = inspect.signature(create_app).parameters
    extra = {k: False for k in ("iniciar_voz", "iniciar_painel") if k in aceita}
    app = create_app(s, conversation=conv, hud_dir=base / "sem-hud", **extra)
    with TestClient(app) as cliente:
        health = cliente.get("/health").json()
        # FastAPI 0.16x guarda os routers incluídos num _IncludedRouter: as rotas vêm do esquema OpenAPI
        rotas = sorted(f"{m.upper()} {caminho}" for caminho, ops in app.openapi().get("paths", {}).items()
                       for m in ops)

    campos = {}
    for k, v in s.model_dump().items():
        if k in {"data_dir", "pii_salt"} or "token" in k or "key" in k:
            continue
        campos[k] = str(v) if isinstance(v, Path) else v
    system = getattr(conv.claude, "system", "")
    return {
        "assistente": health.get("assistente"),
        "capacidades": health.get("capacidades"),
        "chaves_health": sorted(health),
        "rotas": rotas,
        "ferramentas": {n: _h(t.definition()) for n, t in sorted(conv.tools.items())},
        "web": getattr(conv, "web", getattr(conv.claude, "web", None)),
        "tem_plano": (getattr(conv, "plano", None) or getattr(conv.claude, "plano", None)) is not None,
        "tem_coach": (getattr(conv, "coach", None) or getattr(conv.claude, "coach", None)) is not None,
        "system_sha256": hashlib.sha256(system.encode()).hexdigest(),
        # a linha de abrir_app no manifesto lista os programas instalados nesta máquina: fora dela, o hash não
        # depende do PC (no CI não há nenhum dos programas)
        "system_sha256_portatil": hashlib.sha256("\n".join(
            linha for linha in system.splitlines() if not linha.startswith("- abrir_app:")).encode()).hexdigest(),
        "system_inicio": system[:160],
        "settings": campos,
        "tool_ctx": sorted(k for k, v in vars(conv.tool_ctx).items() if v is not None) if conv.tool_ctx else [],
    }


def main(saida: str) -> None:
    base = Path(tempfile.mkdtemp(prefix="paridade-"))
    for nome, sub in (("JARVIS_PASTAS", "pasta"), ("JARVIS_ARQUIVO", "arquivo"), ("JARVIS_CONHECIMENTO", "conhecimento")):
        (base / sub).mkdir()
        os.environ[nome] = str(base / sub)
    os.environ.setdefault("JARVIS_TOKEN", "token-de-teste")
    os.environ["JARVIS_PROATIVO"] = "0"
    os.environ.pop("ANTHROPIC_BASE_URL", None)
    sys.path.insert(0, os.getcwd())
    dados = capturar(base)
    Path(saida).write_text(json.dumps(dados, ensure_ascii=False, indent=1, sort_keys=True, default=str) + "\n",
                           encoding="utf-8")
    print(f"ok: {len(dados['ferramentas'])} ferramentas, {len(dados['rotas'])} rotas")


if __name__ == "__main__":
    main(sys.argv[1])
