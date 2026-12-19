"""Ferramentas de redes sociais: o modelo confere e guarda rascunho.

Aprovar e publicar não existem aqui de propósito: quem aprova é um profissional registrado, pelas rotas com token
(jarvis/api/redes.py). tests/test_redes.py confere que nenhuma ferramenta do registro alcança essas ações.
"""

from __future__ import annotations

from ..redes.contratos import Peca
from ..redes.portoes import relatorio
from . import Tool, ToolContext, ToolError


def _fila(ctx: ToolContext):
    if ctx.redes is None:
        raise ToolError("a fila de redes sociais não está disponível")
    return ctx.redes


def _conferir(p: Peca, ctx: ToolContext) -> str:
    return relatorio(_fila(ctx).conferir(p))


def _salvar(p: Peca, ctx: ToolContext) -> str:
    r = _fila(ctx).salvar(p)
    return f"Rascunho {r.id} salvo, estado {r.estado.value}. Nada foi publicado.\n{relatorio(r.parecer)}"


REDES_TOOLS = [
    Tool(
        name="conferir_post",
        description="Confere um post das redes da ORGATEC contra as regras do CFC, da LGPD, do CDC e das plataformas e "
                    "devolve bloqueios e alertas. Não grava nada. `texto` é tudo o que o público lê.",
        params=Peca,
        run=_conferir,
        summary=lambda p: f"conferir post ({p.natureza.value})",
    ),
    Tool(
        name="salvar_rascunho_post",
        description="Guarda um post como rascunho na fila, com o parecer do checklist. Não publica: só um profissional "
                    "registrado aprova, fora desta conversa.",
        params=Peca,
        run=_salvar,
        summary=lambda p: f"salvar rascunho de post ({p.natureza.value})",
    ),
]
