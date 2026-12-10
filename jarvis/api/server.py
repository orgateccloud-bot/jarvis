"""API do JARVIS: só em 127.0.0.1, protegida por token, com streaming SSE para o HUD."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
from datetime import datetime, timedelta
from pathlib import Path

import psutil
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi import Path as Caminho
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger

from .. import __version__
from ..config import ROOT, Settings, get_settings

HUD_DIST = ROOT / "jarvis-hud" / "dist"
# Só quem abre o HUD por um nome local recebe o token: um site que aponte o próprio domínio para 127.0.0.1
# (DNS rebinding) chega com outro Host e recebe a página sem ele.
HOSTS_LOCAIS = {"127.0.0.1", "localhost", "[::1]"}
from ..conhecimento.base import KnowledgeBase
from ..conhecimento.restrita import BaseRestrita
from ..core.approvals import Approvals
from ..core.audit import AuditChain
from ..core.contracts import ApprovalDecision, ChatRequest, StreamEvent
from ..core.costs import CostLedger
from ..core.llm import (
    PROMPT_TRILHUM,
    SYSTEM_PROMPT,
    ClaudeBrain,
    RuleResponder,
    nota_sem_sistema,
    telemetry_note,
)
from ..core.planos import plano_jarvis
from ..core.router import Tiers
from ..core.session import Conversation, SessionStore
from ..estudos.coach import provedor_coach
from ..estudos.sincronizacao import SincronizacaoTrilhum
from ..estudos.trilhum import Trilhum
from ..proactive.bus import EventBus, ProactiveEvent, event_source
from ..proactive.monitors import Monitor, run_monitor
from ..proactive.reminders import ReminderStore
from ..tools import ToolContext, manifesto, registry
from ..tools.journal import MoveJournal
from ..tools.memory import JarvisMemory

# Ferramentas de um aluno do Trilhum (JARVIS_PLANO): só o plano de estudo, a memória e os lembretes. Arquivos,
# disco, programas e o sistema do PC ficam de fora.
FERRAMENTAS_ALUNO = {"trilhum_agenda", "trilhum_plano", "trilhum_planos", "trilhum_progresso", "memory",
                     "criar_lembrete", "lembretes_listar", "cancelar_lembrete"}


def build_conversation(settings: Settings, claude_client=None, approval_timeout_s: float = 60.0) -> Conversation:
    plano = plano_jarvis(settings.plano_jarvis)
    teto = settings.monthly_budget_usd
    if plano:   # o teto do aluno vem do plano; JARVIS_BUDGET_USD só pode baixar
        teto = min(teto, plano.teto_usd(settings.cambio, settings.teto_fracao))
    ledger = CostLedger(settings.db_path, teto, settings.economy_threshold)
    salt = settings.salt()
    reminders = ReminderStore(settings.db_path)
    memory = JarvisMemory(settings.data_dir, salt=salt)
    memory.semear(settings.user_name)
    knowledge = KnowledgeBase(settings.knowledge_dir())
    if settings.so_trilhum:   # só as áreas jurídicas da base que o JARVIS-IurisNotitia abastece
        knowledge = BaseRestrita(knowledge, settings.areas_juridicas)
    tools = registry(knowledge=knowledge, so_trilhum=settings.so_trilhum)
    web = not settings.so_trilhum
    if plano:
        tools = {k: v for k, v in tools.items() if k in FERRAMENTAS_ALUNO}
    trilhum = Trilhum(settings.trilhum_dir(), settings.trilhum_plano(),
                      sync=SincronizacaoTrilhum.da_config(settings, salt))
    return Conversation(
        claude=ClaudeBrain(settings.max_tokens, settings.user_name, client=claude_client,
                           manifesto=manifesto(tools, web), assistente=settings.assistente,
                           prompt=PROMPT_TRILHUM if settings.so_trilhum else SYSTEM_PROMPT),
        rules=RuleResponder(settings.user_name, ler_sistema=not settings.so_trilhum),
        ledger=ledger,
        audit=AuditChain(settings.data_dir / "audit.jsonl"),
        store=SessionStore(settings.data_dir / "sessions", idle=timedelta(minutes=settings.session_idle_min)),
        salt=salt,
        tiers=Tiers(settings.model_simple, settings.model_medium, settings.model_complex, settings.model_fable,
                    settings.fable_pontos),
        tools=tools,
        tool_ctx=ToolContext(
            roots=settings.tool_roots(), ledger=ledger, reminders=reminders, salt=salt,
            archive=settings.archive_dir(), move_roots=settings.move_roots(), journal=MoveJournal(settings.db_path),
            memory=memory, knowledge=knowledge, trilhum=trilhum,
            bloqueadas=[settings.data_dir],
        ),
        approvals=Approvals(timeout_s=approval_timeout_s),
        plano=plano,
        coach=provedor_coach(trilhum, plano.nome if plano else "") if settings.coach() else None,
        web=web,
        contexto=nota_sem_sistema if settings.so_trilhum else telemetry_note,
    )


def create_app(settings: Settings | None = None, conversation: Conversation | None = None,
               monitor: Monitor | None = None, proactive: bool | None = None,
               hud_dir: Path = HUD_DIST, iniciar_voz: bool = True) -> FastAPI:
    settings = settings or get_settings()
    token = settings.api_token()
    conv = conversation or build_conversation(settings)
    logger.add(settings.data_dir.parent / "logs" / "jarvis.log", rotation="10 MB", retention="30 days")
    bus = EventBus()
    monitor = monitor or Monitor(conv.ledger, conv.tool_ctx.reminders, settings.user_name,
                                 assistente=settings.assistente, ler_sistema=not settings.so_trilhum)
    proactive = settings.proactive if proactive is None else proactive

    # Etapa 2: escuta por voz local. Com a flag em 0, nada disto existe (nem rota, nem processo).
    voz_estado = supervisor = espelho = None
    if settings.voz_local:
        from .voz import EstadoVoz, Supervisor

        # Turno pedido pela voz, para o HUD. Canal próprio: a fila de /events guarda 50 eventos e perderia trechos de texto.
        espelho = EventBus(queue_size=2000)

        def publicar_voz(kind: str, texto: str) -> None:
            bus.publish(ProactiveEvent(kind=kind, titulo="voz", texto=texto, falar=False))

        voz_estado = EstadoVoz(ao_mudar=lambda estado: publicar_voz("voz", estado))
        supervisor = Supervisor(voz_estado) if iniciar_voz else None

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        tasks = [asyncio.create_task(run_monitor(monitor, bus))] if proactive else []
        if settings.whatsapp_avisos and conv.tool_ctx is not None and conv.tool_ctx.trilhum is not None:
            from ..estudos.avisos import montar, run_avisos

            agendador = montar(settings, conv.tool_ctx.trilhum)
            logger.info(f"avisos WhatsApp ligados ({'dry-run' if agendador.envio.dry_run else 'Meta Cloud API'})")
            tasks.append(asyncio.create_task(run_avisos(agendador)))
        if supervisor:
            tasks.append(asyncio.create_task(supervisor.rodar()))
        yield
        if supervisor:
            supervisor.parar()
        for task in tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    # sem /docs, /redoc e /openapi.json: o mapa da API não fica aberto sem token (rotas listadas no README)
    app = FastAPI(title="JARVIS", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.bus = bus
    app.state.monitor = monitor
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def require_token(authorization: str | None = Header(default=None)) -> None:
        given = (authorization or "").removeprefix("Bearer ").strip()
        if not given or not hmac.compare_digest(given, token):
            raise HTTPException(status_code=401, detail="token inválido")

    if voz_estado is not None:
        from .voz import rotas

        app.include_router(rotas(voz_estado, conv, require_token, publicar_voz, espelho=espelho))
        app.state.voz = voz_estado
        app.state.espelho = espelho

    @app.get("/health")
    async def health():
        return {
            "status": "online",
            "versao": __version__,
            "modelos": [settings.model_simple, settings.model_medium, settings.model_complex, settings.model_fable],
            "hora": datetime.now().isoformat(),
        }

    @app.post("/chat/stream", dependencies=[Depends(require_token)])
    async def chat_stream(req: ChatRequest):
        def espelhar(ev: StreamEvent) -> None:
            if espelho is not None and req.origem == "voz":
                espelho.publish(ev)

        async def sse():
            espelhar(StreamEvent(type="pergunta", data=conv.pergunta(req.message)))
            try:
                async for ev in conv.turn(req.session_id, req.message):
                    espelhar(ev)
                    yield f"data: {ev.model_dump_json()}\n\n"
            except Exception as e:  # noqa: BLE001 — nunca deixar o stream morrer sem aviso
                logger.exception("falha no turno")
                espelhar(StreamEvent(type="error", data=f"falha interna: {type(e).__name__}"))
                yield f'data: {{"type":"error","data":"falha interna: {type(e).__name__}"}}\n\n'
                yield 'data: {"type":"done"}\n\n'
            finally:
                espelhar(StreamEvent(type="done"))  # o HUD fecha o turno mesmo se o serviço de voz cair no meio

        return StreamingResponse(sse(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    @app.get("/events", dependencies=[Depends(require_token)])
    async def events(saudacao: bool = Query(default=True, description="saudação ao conectar")):
        greeting = await asyncio.to_thread(monitor.greeting) if saudacao else None
        return StreamingResponse(event_source(bus, greeting), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    @app.get("/sessions/{session_id}/mensagens", dependencies=[Depends(require_token)])
    async def mensagens(session_id: str = Caminho(pattern=r"^[A-Za-z0-9_-]{1,64}$"),  # mesmo formato do ChatRequest
                        limite: int = Query(default=40, ge=1, le=200)):
        return conv.mensagens(session_id, limite)

    @app.post("/approvals/{approval_id}", dependencies=[Depends(require_token)])
    async def decide_approval(approval_id: str, body: ApprovalDecision):
        if not conv.approvals.resolve(approval_id, body.aprovar):
            raise HTTPException(status_code=404, detail="aprovação inexistente ou já decidida")
        if espelho is not None:  # decidida por voz ou por clique, o card do HUD acompanha
            espelho.publish(StreamEvent(type="aprovacao", data={"id": approval_id, "aprovado": body.aprovar}))
        return {"ok": True, "aprovado": body.aprovar}

    @app.get("/costs", dependencies=[Depends(require_token)])
    async def costs():
        return conv.ledger.summary()

    @app.get("/system/status", dependencies=[Depends(require_token)])
    async def system_status():
        if settings.so_trilhum:   # perfil só Trilhum: não lê o Windows (o HUD ignora o 404 e esconde os medidores)
            raise HTTPException(status_code=404, detail="este JARVIS não lê o sistema")
        mem = psutil.virtual_memory()
        boot = datetime.fromtimestamp(psutil.boot_time())
        return {
            "cpu_percent": psutil.cpu_percent(interval=0.1),
            "ram_percent": mem.percent,
            "disk_percent": psutil.disk_usage("C:\\").percent,
            "process_count": len(psutil.pids()),
            "uptime_hours": round((datetime.now() - boot).total_seconds() / 3600, 1),
        }

    @app.get("/audit/verify", dependencies=[Depends(require_token)])
    async def audit_verify():
        return {"integra": conv.audit.verify()}

    # HUD buildado (npm run build) servido pela própria API: sem servidor de desenvolvimento.
    # Montado por último, então as rotas acima têm prioridade.
    index = hud_dir / "index.html"
    if index.exists():
        @app.get("/", include_in_schema=False)
        def hud(request: Request) -> HTMLResponse:
            # lido a cada acesso: um build novo vale sem reiniciar a API
            page = index.read_text(encoding="utf-8")
            host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
            if host in HOSTS_LOCAIS:  # o build em disco nunca tem o token; ele entra só na resposta
                page = page.replace("</head>", f"<script>window.__JARVIS_TOKEN__={json.dumps(token)}</script></head>", 1)
            return HTMLResponse(page, headers={"Cache-Control": "no-store"})

        app.mount("/", StaticFiles(directory=hud_dir), name="hud")
    else:
        logger.warning(f"HUD não buildado ({index} ausente): rode `npm run build` em jarvis-hud")

    return app
