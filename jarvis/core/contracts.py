"""Contratos de dados (Pydantic V2) compartilhados entre núcleo, API e HUD."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Route(StrEnum):
    LOCAL = "local"  # resposta por regra (sem IA), custo zero
    SIMPLE = "simples"  # Haiku 5.5, effort low
    MEDIUM = "media"  # Sonnet 5.5, effort high
    COMPLEX = "complexa"  # Opus 5.5, effort xhigh
    FABLE = "fable"  # Fable 5.2, effort high: só o topo da complexidade (~5% das perguntas) ou /fable


class BudgetState(StrEnum):
    NORMAL = "normal"
    ECONOMY = "economia"  # >= 80% do teto: desce uma camada, effort low
    CAP_REACHED = "teto"  # >= 100%: Claude pausado, só respostas por regra


class Decision(BaseModel):
    route: Route
    model: str | None = None
    effort: Literal["low", "medium", "high", "xhigh"] | None = None
    reason: str
    area: str | None = None  # área especializada detectada (tributario, oab, contabil)
    delegar: str | None = None  # Etapa 3: o pedido é para um agente subordinado (ex.: tributario)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20_000)
    session_id: str = Field(default="default", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    origem: Literal["hud", "voz"] = "hud"  # o turno pedido pela voz é espelhado no HUD


class ApprovalDecision(BaseModel):
    aprovar: bool


class AdiarLembrete(BaseModel):
    minutos: int = Field(default=10, ge=1, le=240)


class StreamEvent(BaseModel):
    """Evento enviado ao HUD por SSE."""

    type: Literal["route", "thinking", "text", "tool", "approval", "usage", "aviso", "error", "done",
                  "pergunta", "aprovacao"]  # os dois últimos só no espelho do turno de voz
    data: Any = None


class UsageRecord(BaseModel):
    at: datetime = Field(default_factory=datetime.now)
    session_id: str
    model: str
    route: Route
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0


class AgentResult(BaseModel):
    """Resultado de um turno, com audit_hash encadeado (cadeia de custódia)."""

    session_id: str
    route: Route
    model: str
    text: str
    cost_usd: float = 0.0
    stop_reason: str | None = None
    at: datetime = Field(default_factory=datetime.now)
    audit_hash: str = ""
