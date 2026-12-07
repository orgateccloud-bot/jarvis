"""Contratos das redes sociais (Pydantic V2): a peça, o parecer dos portões e a aprovação humana."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Rede(StrEnum):
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"
    LINKEDIN = "linkedin"
    YOUTUBE = "youtube"
    TIKTOK = "tiktok"


class Natureza(StrEnum):
    EDUCATIVO = "educativo"
    OFERTA = "oferta"
    INSTITUCIONAL = "institucional"


class Saida(StrEnum):
    BLOQUEAR = "bloquear"    # não vai para aprovação até corrigir
    ESCALAR = "escalar"      # vai com alerta: decisão do aprovador
    REGISTRAR = "registrar"  # entra no pacote de evidências


class Estado(StrEnum):
    RASCUNHO = "rascunho"      # tem bloqueio, ou ainda não passou nos portões
    VERIFICADA = "verificada"  # sem bloqueio: pode ser aprovada
    APROVADA = "aprovada"
    RECUSADA = "recusada"
    PUBLICADA = "publicada"


class Fonte(BaseModel):
    referencia: str = Field(min_length=3, description="Norma e artigo, ex.: LC 214/2025, art. 9º")
    url: str = ""
    conferida_em: date | None = Field(default=None, description="Data em que a fonte oficial foi lida")


class Prova(BaseModel):
    afirmacao: str = Field(min_length=3, description="O que a peça afirma, ex.: 15 anos de mercado")
    arquivo: str = Field(default="", description="Caminho do documento que sustenta a afirmação")


class Midia(BaseModel):
    descricao: str = Field(min_length=3)
    origem: Literal["ia", "humana", "banco"]
    realista: bool = Field(default=False, description="Pessoa, voz, lugar ou evento que parece real")
    rotulada: bool = Field(default=False, description="Traz aviso visível de que foi gerada ou alterada por IA")
    licenca: str = Field(default="", description="Licença comprovada de música, foto, fonte ou logo de terceiros")
    pessoa_real: str = Field(default="", description="Id da autorização de quem aparece ou tem a voz usada")
    metadados_removidos: bool = Field(default=False, description="Os metadados de origem (C2PA) foram retirados")
    ferramenta: str = Field(default="", description="Ferramenta, versão e prompt usados, para o pacote de evidências")


class Peca(BaseModel):
    """Um post, pronto para os portões. `texto` é tudo o que o público lê, inclusive assinatura e rodapé."""

    redes: list[Rede] = Field(min_length=1)
    natureza: Natureza
    texto: str = Field(min_length=1)
    assinante: str = Field(default="", description="Id do profissional que assina, se a peça for assinada")
    revisor: str = Field(default="", description="Id do profissional que revisou o conteúdo técnico")
    fontes: list[Fonte] = Field(default_factory=list)
    provas: list[Prova] = Field(default_factory=list)
    midias: list[Midia] = Field(default_factory=list)
    clientes_citados: list[str] = Field(default_factory=list, description="Ids das autorizações dos clientes citados")
    depoimento_de: str = Field(default="", description="Id da autorização de depoimento")
    parceiro_pago: bool = False
    impulsionada: bool = False
    jurisdicoes: list[Literal["GO", "TO"]] = Field(default_factory=lambda: ["GO"])
    ressalvas: str = Field(default="", description="Ressalva de tema disputado ou pendente de regulamentação")
    sinalizacoes: list[str] = Field(default_factory=list, description="Dúvidas de quem redigiu, para o aprovador")

    def hash(self) -> str:
        """Muda com qualquer campo: é o que liga a aprovação a esta versão exata da peça."""
        canon = json.dumps(self.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(canon.encode()).hexdigest()


class Verificacao(BaseModel):
    item: str
    saida: Saida
    motivo: str
    base: str


class Parecer(BaseModel):
    versao: str
    hash_peca: str
    verificacoes: list[Verificacao] = Field(default_factory=list)

    def _de(self, saida: Saida) -> list[Verificacao]:
        return [v for v in self.verificacoes if v.saida is saida]

    @property
    def bloqueios(self) -> list[Verificacao]:
        return self._de(Saida.BLOQUEAR)

    @property
    def alertas(self) -> list[Verificacao]:
        return self._de(Saida.ESCALAR)

    @property
    def pode_aprovar(self) -> bool:
        return not self.bloqueios


class Aprovacao(BaseModel):
    aprovador: str
    em: datetime = Field(default_factory=datetime.now)
    hash_peca: str
    alertas_vistos: list[str] = Field(default_factory=list)
