"""Perfil de cada JARVIS no motor único: um código, um processo por perfil (principal, Tributário, Trilhum...).

Um perfil é um conjunto nomeado de padrões de ambiente (`JARVIS_*`) em config/perfis/<id>.json. Ele só preenche o que
não veio de fora: a variável de ambiente e o .env sempre vencem. Assim todo o código que lê o ambiente (config.py, voz,
subprocessos) enxerga o perfil sem saber que ele existe, e o perfil "principal" (vazio) é o JARVIS de hoje.

Segredos nunca vão no perfil, que fica no Git: chave, token, salt, senha e credencial são recusados na leitura.
"""

from __future__ import annotations

import os
import re
from collections.abc import MutableMapping
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

PERFIS_DIR = Path(__file__).resolve().parent.parent / "config" / "perfis"
PADRAO = "principal"

_CHAVE = re.compile(r"^JARVIS_[A-Z0-9_]+$")
_SEGREDO = re.compile(r"(KEY|TOKEN|SALT|SENHA|SECRET|CREDENCIA)", re.IGNORECASE)


class Perfil(BaseModel):
    """Contrato de um perfil (config/perfis/<id>.json)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    descricao: str = Field(min_length=1)
    ambiente: dict[str, str] = Field(default_factory=dict)

    @field_validator("ambiente")
    @classmethod
    def _so_configuracao(cls, ambiente: dict[str, str]) -> dict[str, str]:
        for chave in ambiente:
            if not _CHAVE.match(chave):
                raise ValueError(f"{chave}: o perfil só define variáveis JARVIS_*")
            if _SEGREDO.search(chave):
                raise ValueError(f"{chave}: segredo não vai no perfil (fica no .env, fora do Git)")
        return ambiente


def perfil_ativo(environ: MutableMapping[str, str] | None = None) -> str:
    """Id do perfil deste processo: JARVIS_PERFIL ou "principal"."""
    env = os.environ if environ is None else environ
    return (env.get("JARVIS_PERFIL", "") or PADRAO).strip().lower()


@lru_cache
def carregar(perfil_id: str, pasta: Path = PERFIS_DIR) -> Perfil:
    """Lê e valida config/perfis/<id>.json. Perfil inexistente é erro: o processo não sobe com o perfil errado."""
    arquivo = pasta / f"{perfil_id}.json"
    if not arquivo.is_file():
        existentes = sorted(p.stem for p in pasta.glob("*.json"))
        raise ValueError(f"perfil {perfil_id!r} não existe em {pasta} (existem: {', '.join(existentes) or 'nenhum'})")
    perfil = Perfil.model_validate_json(arquivo.read_text(encoding="utf-8"))
    if perfil.id != perfil_id:
        raise ValueError(f"{arquivo.name}: o id interno ({perfil.id!r}) difere do nome do arquivo")
    return perfil


def aplicar(perfil: Perfil, environ: MutableMapping[str, str] | None = None) -> list[str]:
    """Preenche o ambiente com os padrões do perfil sem sobrescrever nada. Devolve as chaves que o perfil definiu."""
    env = os.environ if environ is None else environ
    aplicadas = []
    for chave, valor in perfil.ambiente.items():
        if chave not in env:
            env[chave] = valor
            aplicadas.append(chave)
    return aplicadas


def listar(pasta: Path = PERFIS_DIR) -> list[str]:
    return sorted(p.stem for p in pasta.glob("*.json"))
