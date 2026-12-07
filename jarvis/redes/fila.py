"""Fila das peças: rascunho, aprovação de um profissional registrado e liberação com trilha.

`liberar_para_publicar` é a única saída para uma rede: refaz o checklist, confere se a peça é a mesma que foi
aprovada e sela o pacote de evidências na AuditChain antes de qualquer publicação. O modelo não alcança este serviço:
ele só tem as ferramentas de conferir e de salvar rascunho (jarvis/tools/redes.py).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol

from ..core.audit import AuditChain
from ..core.contracts import AgentResult, Route
from .cadastro import Cadastro, carregar
from .contratos import Aprovacao, Estado, Parecer, Peca
from .portoes import conferir


class ErroDaFila(Exception):
    """Regra de negócio recusou a ação; a mensagem vai para quem pediu."""


class PecaDesconhecida(ErroDaFila):
    pass


class Publicador(Protocol):
    """O que a etapa 2 implementa: entrega a peça a uma rede e devolve o identificador do post."""

    def publicar(self, peca: Peca, pacote: dict[str, Any]) -> str: ...


class PublicadorDesligado:
    """Enquanto nenhuma rede estiver ligada, nada sai daqui."""

    def publicar(self, peca: Peca, pacote: dict[str, Any]) -> str:
        raise ErroDaFila("A publicação ainda não está ligada: nenhuma rede foi conectada.")


@dataclass
class Registro:
    id: str
    criada_em: str
    estado: Estado
    peca: Peca
    parecer: Parecer
    aprovacao: Aprovacao | None = None
    motivo_recusa: str = ""

    def para_api(self) -> dict[str, Any]:
        return {
            "id": self.id, "criada_em": self.criada_em, "estado": self.estado.value,
            "peca": self.peca.model_dump(mode="json"), "parecer": self.parecer.model_dump(mode="json"),
            "pode_aprovar": self.parecer.pode_aprovar,
            "aprovacao": self.aprovacao.model_dump(mode="json") if self.aprovacao else None,
            "motivo_recusa": self.motivo_recusa,
        }


class Fila:
    def __init__(self, db_path: Path, pasta: Path, audit: AuditChain, hoje=date.today):
        self.db_path = db_path
        self.pasta = pasta
        self.audit = audit
        self.hoje = hoje
        self._lock = threading.Lock()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.execute(
                """CREATE TABLE IF NOT EXISTS redes_pecas (
                    id TEXT PRIMARY KEY, criada_em TEXT NOT NULL, estado TEXT NOT NULL, peca TEXT NOT NULL,
                    parecer TEXT NOT NULL, aprovacao TEXT, motivo_recusa TEXT NOT NULL DEFAULT '')"""
            )

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def cadastro(self) -> Cadastro:
        return carregar(self.pasta / "cadastro.json")

    def conferir(self, peca: Peca) -> Parecer:
        return conferir(peca, self.cadastro(), self.hoje())

    def _estado_de(self, parecer: Parecer) -> Estado:
        return Estado.VERIFICADA if parecer.pode_aprovar else Estado.RASCUNHO

    def salvar(self, peca: Peca) -> Registro:
        parecer = self.conferir(peca)
        registro = Registro(id=uuid.uuid4().hex[:12], criada_em=datetime.now().isoformat(timespec="seconds"),
                            estado=self._estado_de(parecer), peca=peca, parecer=parecer)
        with self._lock, self._conn() as c:
            c.execute("INSERT INTO redes_pecas (id, criada_em, estado, peca, parecer) VALUES (?,?,?,?,?)",
                      (registro.id, registro.criada_em, registro.estado.value, peca.model_dump_json(),
                       parecer.model_dump_json()))
        return registro

    def _de_linha(self, linha: tuple) -> Registro:
        id_, criada_em, estado, peca, parecer, aprovacao, motivo = linha
        return Registro(id=id_, criada_em=criada_em, estado=Estado(estado), peca=Peca.model_validate_json(peca),
                        parecer=Parecer.model_validate_json(parecer),
                        aprovacao=Aprovacao.model_validate_json(aprovacao) if aprovacao else None,
                        motivo_recusa=motivo)

    def obter(self, peca_id: str) -> Registro:
        with self._conn() as c:
            linha = c.execute("SELECT * FROM redes_pecas WHERE id = ?", (peca_id,)).fetchone()
        if linha is None:
            raise PecaDesconhecida(f"Peça {peca_id} não existe.")
        return self._de_linha(linha)

    def listar(self) -> list[Registro]:
        with self._conn() as c:
            linhas = c.execute("SELECT * FROM redes_pecas ORDER BY criada_em DESC").fetchall()
        return [self._de_linha(x) for x in linhas]

    def _gravar(self, r: Registro) -> None:
        with self._lock, self._conn() as c:
            c.execute(
                "UPDATE redes_pecas SET estado=?, peca=?, parecer=?, aprovacao=?, motivo_recusa=? WHERE id=?",
                (r.estado.value, r.peca.model_dump_json(), r.parecer.model_dump_json(),
                 r.aprovacao.model_dump_json() if r.aprovacao else None, r.motivo_recusa, r.id),
            )

    def _selar(self, acao: str, texto: str) -> str:
        selado = self.audit.seal(AgentResult(session_id="redes", route=Route.LOCAL, model=f"redes:{acao}", text=texto))
        return selado.audit_hash

    def editar(self, peca_id: str, peca: Peca) -> Registro:
        """Qualquer mudança refaz os portões e derruba uma aprovação anterior."""
        r = self.obter(peca_id)
        if r.estado is Estado.PUBLICADA:
            raise ErroDaFila("Peça publicada não muda: faça outra.")
        r.peca, r.parecer, r.aprovacao, r.motivo_recusa = peca, self.conferir(peca), None, ""
        r.estado = self._estado_de(r.parecer)
        self._gravar(r)
        return r

    def aprovar(self, peca_id: str, aprovador: str, alertas_vistos: list[str]) -> Registro:
        r = self.obter(peca_id)
        if r.estado not in (Estado.RASCUNHO, Estado.VERIFICADA):
            raise ErroDaFila(f"Peça em estado {r.estado.value} não pode ser aprovada.")
        quem = self.cadastro().profissional(aprovador)
        if quem is None or not quem.completo or not quem.pode_aprovar:
            raise ErroDaFila(f"{aprovador!r} não é profissional registrado com permissão para aprovar.")
        r.parecer = self.conferir(r.peca)  # o cadastro pode ter mudado depois do rascunho
        if not r.parecer.pode_aprovar:
            self._gravar(r)
            raise ErroDaFila("Peça com bloqueio: " + ", ".join(sorted({v.item for v in r.parecer.bloqueios})) + ".")
        faltam = {v.item for v in r.parecer.alertas} - set(alertas_vistos)
        if faltam:
            raise ErroDaFila("Declare ciência dos alertas: " + ", ".join(sorted(faltam)) + ".")
        r.aprovacao = Aprovacao(aprovador=aprovador, hash_peca=r.peca.hash(), alertas_vistos=sorted(alertas_vistos))
        r.estado = Estado.APROVADA
        self._gravar(r)
        self._selar("aprovar", f"{r.id} {r.aprovacao.hash_peca} por {aprovador}")
        return r

    def recusar(self, peca_id: str, por: str, motivo: str) -> Registro:
        r = self.obter(peca_id)
        if r.estado is Estado.PUBLICADA:
            raise ErroDaFila("Peça publicada não pode ser recusada.")
        r.estado, r.aprovacao, r.motivo_recusa = Estado.RECUSADA, None, motivo
        self._gravar(r)
        self._selar("recusar", f"{r.id} por {por}")
        return r

    def liberar_para_publicar(self, peca_id: str) -> dict[str, Any]:
        """A única saída para uma rede. Devolve o pacote de evidências, já selado na trilha."""
        r = self.obter(peca_id)
        if r.estado is not Estado.APROVADA or r.aprovacao is None:
            raise ErroDaFila("Só peça aprovada por profissional registrado pode ser liberada.")
        if r.peca.hash() != r.aprovacao.hash_peca:
            r.estado, r.aprovacao = self._estado_de(r.parecer), None
            self._gravar(r)
            raise ErroDaFila("A peça mudou depois de aprovada: a aprovação caiu.")
        parecer = self.conferir(r.peca)  # autorização vencida ou norma nova aparecem aqui
        novos = {v.item for v in parecer.alertas} - set(r.aprovacao.alertas_vistos)
        if not parecer.pode_aprovar or novos:
            r.parecer, r.estado, r.aprovacao = parecer, self._estado_de(parecer), None
            self._gravar(r)
            raise ErroDaFila("A situação mudou desde a aprovação: confira o parecer e aprove de novo.")
        pacote = {
            "peca_id": r.id, "hash_peca": r.aprovacao.hash_peca, "peca": r.peca.model_dump(mode="json"),
            "parecer": parecer.model_dump(mode="json"), "aprovacao": r.aprovacao.model_dump(mode="json"),
        }
        corpo = json.dumps(pacote, sort_keys=True, ensure_ascii=False, indent=2)
        hash_pacote = hashlib.sha256(corpo.encode()).hexdigest()
        pasta = self.pasta / "evidencias"
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"{r.id}.json").write_text(corpo, encoding="utf-8")
        audit_hash = self._selar("liberar", f"{r.id} pacote {hash_pacote} por {r.aprovacao.aprovador}")
        return {**pacote, "hash_pacote": hash_pacote, "audit_hash": audit_hash}
