"""Cadastro da ORGATEC para as redes: registros no CRC, quem aprova e as autorizações arquivadas.

Fica em dados/redes/cadastro.json, fora do git: o repositório é público. É lido a cada uso, para que uma correção
valha sem reiniciar. Arquivo ausente ou estragado vira cadastro vazio, e cadastro vazio bloqueia: falha fechada.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from loguru import logger
from pydantic import BaseModel, Field, ValidationError

from .contratos import Rede


class Organizacao(BaseModel):
    razao_social: str = ""
    registro_crc: dict[str, str] = Field(default_factory=dict, description="Registro por UF, ex.: {'GO': '...'}")
    contatos_publicos: list[str] = Field(default_factory=list, description="E-mail e telefone que podem aparecer")


class Profissional(BaseModel):
    id: str
    nome: str = ""
    categoria: str = ""  # contador ou técnico em contabilidade
    crc: str = ""
    pode_aprovar: bool = False
    titulos: list[str] = Field(default_factory=list)  # títulos que ele pode exibir, conferidos

    @property
    def completo(self) -> bool:
        return bool(self.nome and self.categoria and self.crc)


class Autorizacao(BaseModel):
    id: str
    pessoa: str = ""
    tipos: list[str] = Field(default_factory=list)  # nome, depoimento, voz, imagem
    arquivo: str = ""                               # o termo assinado
    valida_ate: date | None = None
    canais: list[Rede] = Field(default_factory=list)

    def vale(self, tipo: str, redes: list[Rede], hoje: date) -> bool:
        """Só vale com o termo no disco, dentro do prazo, para o tipo e para todas as redes da peça."""
        return (tipo in self.tipos and bool(self.arquivo) and Path(self.arquivo).is_file()
                and (self.valida_ate is None or hoje <= self.valida_ate)
                and all(r in self.canais for r in redes))


class Cadastro(BaseModel):
    organizacao: Organizacao = Field(default_factory=Organizacao)
    profissionais: list[Profissional] = Field(default_factory=list)
    encarregado: str = ""
    autorizacoes: list[Autorizacao] = Field(default_factory=list)

    def profissional(self, id_: str) -> Profissional | None:
        return next((p for p in self.profissionais if p.id == id_), None)

    def autorizacao(self, id_: str) -> Autorizacao | None:
        return next((a for a in self.autorizacoes if a.id == id_), None)


def carregar(path: Path) -> Cadastro:
    if not path.exists():
        return Cadastro()
    try:
        return Cadastro.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, ValidationError) as e:
        logger.warning(f"{path.name} ilegível, tratado como vazio: {type(e).__name__}")
        return Cadastro()
