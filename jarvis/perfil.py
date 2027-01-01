"""Perfil de cada JARVIS no motor único: um código, um processo por perfil (principal, Tributário, Trilhum...).

Um perfil é um conjunto nomeado de padrões de ambiente (`JARVIS_*`) em config/perfis/<id>.json. Assim todo o código que
lê o ambiente (config.py, voz, subprocessos) enxerga o perfil sem saber que ele existe, e o perfil "principal" (vazio) é
o JARVIS de hoje.

O ambiente do processo é montado por `preparar_ambiente`, nesta ordem de precedência:
1. a variável de ambiente de fato (a linha de comando, o Agendador);
2. config/perfis/<id>.env, só deste perfil e fora do Git (segredos dele, JARVIS_DATA_DIR);
3. config/perfis/<id>.json, o perfil;
4. o .env da raiz, comum aos quatro (a chave da Anthropic, por exemplo).
O perfil vence o .env comum de propósito: o .env do principal liga a voz (JARVIS_VOZ_LOCAL=1), e os outros perfis a
desligam, porque só um processo pode usar o microfone.

Segredos nunca vão no perfil JSON, que fica no Git: chave, token, salt, senha e credencial são recusados na leitura.
"""

from __future__ import annotations

import os
import re
from collections.abc import MutableMapping
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values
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


def arquivo_env(perfil_id: str, pasta: Path = PERFIS_DIR) -> Path:
    """.env só deste perfil (config/perfis/<id>.env), fora do Git: os segredos e a pasta de dados dele."""
    return pasta / f"{perfil_id}.env"


def pasta_dados(perfil_id: str, raiz: Path) -> Path:
    """Pasta de dados padrão (sem JARVIS_DATA_DIR): dados/ no principal, como sempre; dados-<id>/ nos outros, para que
    dois processos nunca dividam o banco, o token e o custo do mês."""
    return raiz / "dados" if perfil_id == PADRAO else raiz / f"dados-{perfil_id}"


def pastas_de_dados(raiz: Path, pasta: Path = PERFIS_DIR) -> list[Path]:
    """As pastas de dados de todos os perfis: dados*/ na raiz e o JARVIS_DATA_DIR do .env de cada um. Um perfil não lê
    o banco, o token nem as conversas dos outros."""
    achadas = {pasta_dados(PADRAO, raiz), *(p for p in raiz.glob("dados-*") if p.is_dir())}
    for perfil_id in listar(pasta):
        achadas.add(pasta_dados(perfil_id, raiz))
        if propria := dotenv_values(arquivo_env(perfil_id, pasta)).get("JARVIS_DATA_DIR"):
            achadas.add(Path(propria) if Path(propria).is_absolute() else raiz / propria)
    return sorted(achadas)


def sufixo(perfil_id: str) -> str:
    """Sufixo dos arquivos de log: nenhum no principal (os nomes de hoje), -<id> nos outros."""
    return "" if perfil_id == PADRAO else f"-{perfil_id}"


def preparar_ambiente(raiz: Path, environ: MutableMapping[str, str] | None = None,
                      pasta: Path = PERFIS_DIR) -> str:
    """Monta o ambiente do processo (ordem de precedência no topo do módulo) sem sobrescrever nada que já exista.
    O perfil pode vir do .env comum (JARVIS_PERFIL=...), por isso ele é lido antes. Devolve o id do perfil."""
    env = os.environ if environ is None else environ
    comum = {k: v for k, v in dotenv_values(raiz / ".env").items() if v is not None}
    perfil_id = perfil_ativo({**comum, **env})
    perfil = carregar(perfil_id, pasta)
    proprio = {k: v for k, v in dotenv_values(arquivo_env(perfil_id, pasta)).items() if v is not None}
    for origem in (proprio, perfil.ambiente, comum):
        for chave, valor in origem.items():
            if chave not in env:
                env[chave] = valor
    return perfil_id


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
