"""Rotas das redes sociais: a aprovação humana entra por aqui, sempre com o token da API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..redes.fila import ErroDaFila, Fila, PecaDesconhecida


class PedidoDeAprovacao(BaseModel):
    aprovador: str = Field(min_length=1, description="Id do profissional no cadastro")
    alertas_vistos: list[str] = Field(default_factory=list, description="Itens de alerta que ele declarou ter visto")


class PedidoDeRecusa(BaseModel):
    por: str = Field(min_length=1)
    motivo: str = ""


def _falha(e: ErroDaFila) -> HTTPException:
    return HTTPException(status_code=404 if isinstance(e, PecaDesconhecida) else 409, detail=str(e))


def rotas(fila: Fila, exigir_token) -> APIRouter:
    r = APIRouter(prefix="/redes", dependencies=[Depends(exigir_token)])

    @r.get("/pecas")
    def listar() -> list[dict]:
        return [x.para_api() for x in fila.listar()]

    @r.get("/pecas/{peca_id}")
    def obter(peca_id: str) -> dict:
        try:
            return fila.obter(peca_id).para_api()
        except ErroDaFila as e:
            raise _falha(e) from e

    @r.post("/pecas/{peca_id}/aprovar")
    def aprovar(peca_id: str, pedido: PedidoDeAprovacao) -> dict:
        try:
            return fila.aprovar(peca_id, pedido.aprovador, pedido.alertas_vistos).para_api()
        except ErroDaFila as e:
            raise _falha(e) from e

    @r.post("/pecas/{peca_id}/recusar")
    def recusar(peca_id: str, pedido: PedidoDeRecusa) -> dict:
        try:
            return fila.recusar(peca_id, pedido.por, pedido.motivo).para_api()
        except ErroDaFila as e:
            raise _falha(e) from e

    return r
