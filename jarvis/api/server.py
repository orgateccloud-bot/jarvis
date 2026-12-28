"""API do JARVIS: só em 127.0.0.1, protegida por token, com streaming SSE para o HUD. No modo servidor
(JARVIS_MODO=servidor), atrás do Caddy numa VM: login com senha + TOTP e sessão em cookie (ver login.py)."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs

import anthropic
import psutil
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi import Path as Caminho
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger

from .. import __version__
from ..config import ROOT, Settings, get_settings
from ..perfil import pastas_de_dados, sufixo

HUD_DIST = ROOT / "jarvis-hud" / "dist"
# Só quem abre o HUD por um nome local recebe o token: um site que aponte o próprio domínio para 127.0.0.1
# (DNS rebinding) chega com outro Host e recebe a página sem ele.
HOSTS_LOCAIS = {"127.0.0.1", "localhost", "[::1]"}
from ..conhecimento.base import KnowledgeBase
from ..conhecimento.restrita import BaseRestrita
from ..core.approvals import Approvals
from ..core.audit import AuditChain
from ..core.contracts import AdiarLembrete, ApprovalDecision, ChatRequest, StreamEvent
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
from ..proactive.bus import EventBus, ProactiveEvent, event_source
from ..proactive.monitors import Monitor, run_monitor
from ..proactive.reminders import ReminderStore
from ..redes.fila import Fila
from ..tools import ToolContext, manifesto, registry
from ..tools.journal import MoveJournal
from ..tools.memory import JarvisMemory
from .login import COOKIE, SESSAO_S, Portaria, mesma_origem, pagina_login


def clientes_proprios(settings: Settings) -> dict:
    """Agente com JARVIS_AGENTE_<ID>_API_KEY ganha um cliente da Anthropic só dele (o gasto sai separado no console).
    A chave vai do ambiente direto para o cliente: não é guardada nem registrada em log."""
    return {a: anthropic.AsyncAnthropic(api_key=chave) for a in settings.agentes if (chave := settings.chave_agente(a))}


def build_orquestrador(settings: Settings, audit: AuditChain, ledger: CostLedger, client, salt: str, knowledge,
                       clientes: dict | None = None):
    """Etapa 3: o orquestrador dos agentes (None com JARVIS_AGENTES vazio ou 0)."""
    if not settings.agentes:
        return None
    from ..agentes.orquestrador import Orquestrador
    from ..agentes.registro import Registro

    return Orquestrador(Registro(settings.db_path), audit, ledger, client=client, salt=salt,
                        pasta=settings.agentes_dir(), conhecimento=knowledge, ativos=settings.agentes,
                        espera_s=settings.agentes_espera_s, clientes=clientes)


# Ferramentas de um aluno do Trilhum (JARVIS_PLANO): só o plano de estudo, a memória e os lembretes. Arquivos,
# disco, programas e o sistema do PC ficam de fora.
FERRAMENTAS_ALUNO = {"trilhum_agenda", "trilhum_plano", "trilhum_planos", "trilhum_progresso", "memory",
                     "criar_lembrete", "lembretes_listar", "cancelar_lembrete"}


def build_conversation(settings: Settings, claude_client=None, approval_timeout_s: float = 60.0,
                       agent_client=None) -> Conversation:
    """agent_client: cliente do Claude de todos os agentes, acima das chaves próprias (os testes usam um falso
    separado). Sem ele, o agente com chave própria usa um cliente só dele e os outros, o do JARVIS."""
    plano = plano_jarvis(settings.plano_jarvis)
    teto = settings.monthly_budget_usd
    if plano:   # o teto do aluno vem do plano; JARVIS_BUDGET_USD só pode baixar
        teto = min(teto, plano.teto_usd(settings.cambio, settings.teto_fracao))
    ledger = CostLedger(settings.db_path, teto, settings.economy_threshold)
    salt = settings.salt()
    reminders = ReminderStore(settings.db_path)
    memory = JarvisMemory(settings.data_dir, salt=salt)
    memory.semear(settings.user_name)
    audit = AuditChain(settings.data_dir / "audit.jsonl")
    knowledge = KnowledgeBase(settings.knowledge_dir())
    if settings.so_trilhum:   # só as áreas jurídicas da base que o JARVIS-IurisNotitia abastece
        knowledge = BaseRestrita(knowledge, settings.areas_juridicas)
    claude_client = claude_client or anthropic.AsyncAnthropic()
    agentes = build_orquestrador(settings, audit, ledger, agent_client or claude_client, salt, knowledge,
                                 clientes=None if agent_client is not None else clientes_proprios(settings))
    tools = registry(knowledge=knowledge, redes=settings.redes, estudos=settings.estudos,
                     so_trilhum=settings.so_trilhum, servidor=settings.servidor)
    sem_sistema = settings.so_trilhum or settings.servidor   # nada de ler CPU, RAM ou disco do PC
    web = not settings.so_trilhum
    if plano:
        tools = {k: v for k, v in tools.items() if k in FERRAMENTAS_ALUNO}
    trilhum = None
    if settings.estudos or settings.so_trilhum:   # perfil trilhum
        from ..estudos.sincronizacao import SincronizacaoTrilhum
        from ..estudos.trilhum import Trilhum

        trilhum = Trilhum(settings.trilhum_dir(), settings.trilhum_plano(),
                          sync=SincronizacaoTrilhum.da_config(settings, salt))
    if agentes is not None:
        from ..tools.agentes import ferramentas_agentes

        tools |= {t.name: t for t in ferramentas_agentes(agentes.catalogo())}
    return Conversation(
        claude=ClaudeBrain(settings.max_tokens, settings.user_name, client=claude_client,
                           manifesto=manifesto(tools, web), assistente=settings.assistente,
                           prompt=PROMPT_TRILHUM if settings.so_trilhum else SYSTEM_PROMPT),
        rules=RuleResponder(settings.user_name, ler_sistema=not sem_sistema,
                            aviso_sem_sistema=AVISO_SERVIDOR if settings.servidor else None),
        ledger=ledger,
        audit=audit,
        store=SessionStore(settings.data_dir / "sessions", idle=timedelta(minutes=settings.session_idle_min)),
        salt=salt,
        tiers=Tiers(settings.model_simple, settings.model_medium, settings.model_complex, settings.model_fable,
                    settings.fable_pontos),
        tools=tools,
        tool_ctx=ToolContext(
            roots=settings.tool_roots(), ledger=ledger, reminders=reminders, salt=salt,
            archive=settings.archive_dir(), move_roots=settings.move_roots(), journal=MoveJournal(settings.db_path),
            memory=memory, knowledge=knowledge, agentes=agentes, trilhum=trilhum,
            redes=Fila(settings.db_path, settings.data_dir / "redes", audit) if settings.redes else None,
            bloqueadas=[settings.data_dir, *pastas_de_dados(ROOT)],
        ),
        approvals=Approvals(timeout_s=approval_timeout_s),
        plano=plano,
        coach=_coach(settings, trilhum, plano),
        web=web,
        contexto=nota_sem_sistema if sem_sistema else telemetry_note,
    )


class SemMoldura:
    """Nenhum site pode pôr o HUD ou o login dentro de um iframe e induzir o clique em "Aprovar".
    ASGI puro: só acrescenta cabeçalhos e não toca no streaming do chat."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def enviar(mensagem):
            if mensagem["type"] == "http.response.start":
                mensagem = {**mensagem, "headers": [*mensagem.get("headers", []),
                                                    (b"content-security-policy", b"frame-ancestors 'none'"),
                                                    (b"x-frame-options", b"DENY")]}
            await send(mensagem)

        await self.app(scope, receive, enviar if scope["type"] == "http" else send)


AVISO_SERVIDOR = "Não leio o PC daqui, {nome}: este JARVIS roda no servidor. O do PC cuida do Windows."


def _coach(settings: Settings, trilhum, plano):
    """Nota do coach de constância (perfil trilhum); None sem o Trilhum ou com o coach desligado."""
    if trilhum is None or not settings.coach():
        return None
    from ..estudos.coach import provedor_coach

    return provedor_coach(trilhum, plano.nome if plano else "")


def caminhos(rotas, prefixo: str = ""):
    """Caminhos de todas as rotas, descendo nos routers incluídos. Desde a FastAPI 0.16x, include_router guarda um
    _IncludedRouter em app.routes, e as rotas dele (painel, agentes, voz, redes) só aparecem em original_router."""
    for r in rotas:
        interno = getattr(r, "original_router", None)
        if interno is not None:
            contexto = getattr(r, "include_context", None)
            yield from caminhos(interno.routes, prefixo + getattr(contexto, "prefix", ""))
        else:
            yield prefixo + getattr(r, "path", "")


def capacidades(app: FastAPI, settings: Settings) -> dict[str, bool]:
    """O que este JARVIS tem, lido das rotas montadas: o HUD liga cards e botões por aqui, sem código por branch."""
    rotas = set(caminhos(app.routes))
    tem = lambda prefixo: any(p == prefixo or p.startswith(prefixo + "/") for p in rotas)
    return {
        "voz": tem("/voz"),
        "sistema": tem("/system/status") and not getattr(settings, "so_trilhum", False),  # só Trilhum: 404
        "painel": tem("/painel"),
        "agentes": tem("/agentes"),
        "plano": bool(getattr(settings, "plano_jarvis", "")),  # instância de aluno: o modelo vem do plano
    }


def create_app(settings: Settings | None = None, conversation: Conversation | None = None,
               monitor: Monitor | None = None, proactive: bool | None = None,
               hud_dir: Path = HUD_DIST, iniciar_voz: bool = True, painel_servicos: tuple | None = None,
               iniciar_painel: bool = True) -> FastAPI:
    settings = settings or get_settings()
    servidor = settings.servidor
    # modo servidor: nada de token na página nem na rede; só a sessão aberta com senha + TOTP
    portaria = Portaria(*settings.login_servidor(), proxies=settings.proxies_confiaveis()) if servidor else None
    token = None if servidor else settings.api_token()
    conv = conversation or build_conversation(settings)
    # um arquivo por perfil: quatro processos girando o mesmo log se atropelam no Windows
    logger.add(settings.data_dir.parent / "logs" / f"jarvis{sufixo(settings.perfil)}.log", rotation="10 MB",
               retention="30 days")
    bus = EventBus()
    psutil.cpu_percent(interval=None)  # primeira leitura: as seguintes medem desde a anterior, sem esperar
    agentes = conv.tool_ctx.agentes if conv.tool_ctx else None
    if agentes is not None:
        agentes.publicar = bus.publish   # Etapa 3: fim de tarefa, falha, recusa e configuração vão ao HUD
    monitor = monitor or Monitor(conv.ledger, conv.tool_ctx.reminders, settings.user_name,
                                 assistente=settings.assistente,
                                 ler_sistema=not (settings.so_trilhum or servidor))
    proactive = settings.proactive if proactive is None else proactive

    # Etapa 2: escuta por voz local. Com a flag em 0, nada disto existe (nem rota, nem processo).
    voz_estado = supervisor = espelho = None
    if settings.voz_local and not servidor:   # a escuta usa o microfone do PC
        from .voz import EstadoVoz, Supervisor

        # Turno pedido pela voz, para o HUD. Canal próprio: a fila de /events guarda 50 eventos e perderia trechos de texto.
        espelho = EventBus(queue_size=2000)

        def publicar_voz(kind: str, texto: str) -> None:
            bus.publish(ProactiveEvent(kind=kind, titulo="voz", texto=texto, falar=False))

        voz_estado = EstadoVoz(ao_mudar=lambda estado: publicar_voz("voz", estado))
        supervisor = Supervisor(voz_estado) if iniciar_voz else None

    # Painel fiscal do HUD (card tributário e card do cliente). JARVIS_PAINEL=0: sem rotas e sem coleta.
    coleta = clientes = None
    if settings.painel:
        from ..painel.clientes import montar_servico
        from ..painel.coleta import ArmazemPainel, ServicoColeta
        from ..painel.fontes import carregar

        coleta, clientes = painel_servicos or (
            ServicoColeta(ArmazemPainel(settings.db_path), carregar(settings.fontes_fiscais())),
            montar_servico(settings),
        )

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        tasks = [asyncio.create_task(run_monitor(monitor, bus))] if proactive else []
        if supervisor:
            tasks.append(asyncio.create_task(supervisor.rodar()))
        if settings.whatsapp_avisos and conv.tool_ctx is not None and conv.tool_ctx.trilhum is not None:
            from ..estudos.avisos import montar, run_avisos

            agendador = montar(settings, conv.tool_ctx.trilhum)
            logger.info(f"avisos WhatsApp ligados ({'dry-run' if agendador.envio.dry_run else 'Meta Cloud API'})")
            tasks.append(asyncio.create_task(run_avisos(agendador)))
        if coleta is not None and iniciar_painel:
            from ..painel.coleta import repetir

            fiscal_s, clientes_s = settings.fiscal_intervalo_min * 60, settings.clientes_intervalo_min * 60
            tasks.append(asyncio.create_task(repetir(coleta.coletar, fiscal_s, "fontes fiscais")))
            tasks.append(asyncio.create_task(repetir(clientes.atualizar, clientes_s, "fontes de clientes",
                                                     espera_inicial_s=60)))
        yield
        if agentes is not None:
            await agentes.encerrar()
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
    app.add_middleware(SemMoldura)

    def logado(request: Request) -> bool:
        return portaria is not None and portaria.valida(request.cookies.get(COOKIE))

    def require_token(request: Request, authorization: str | None = Header(default=None)) -> None:
        if servidor:
            if not logado(request):
                raise HTTPException(status_code=401, detail="sessão inválida")
            if request.method == "POST" and not mesma_origem(request.headers.get("origin"),
                                                             request.headers.get("host")):
                raise HTTPException(status_code=403, detail="origem recusada")
            return
        given = (authorization or "").removeprefix("Bearer ").strip()
        if not given or not hmac.compare_digest(given, token):
            raise HTTPException(status_code=401, detail="token inválido")

    if servidor:
        @app.get("/login", include_in_schema=False)
        def login_pagina(request: Request):
            if logado(request):
                return RedirectResponse("/", status_code=303)
            return HTMLResponse(pagina_login(), headers={"Cache-Control": "no-store"})

        @app.post("/login", include_in_schema=False)
        async def login_entrar(request: Request):
            if not mesma_origem(request.headers.get("origin"), request.headers.get("host")):
                return HTMLResponse(pagina_login("Origem recusada."), status_code=403)
            corpo = parse_qs((await request.body())[:4096].decode("utf-8", "replace"))
            origem = portaria.origem(request.client.host if request.client else None,
                                     request.headers.get("x-forwarded-for"))
            status, sid = portaria.entrar(origem, (corpo.get("senha") or [""])[0], (corpo.get("codigo") or [""])[0])
            if status == "bloqueado":
                logger.warning(f"login bloqueado por excesso de tentativas (origem {origem})")
                return HTMLResponse(pagina_login("Muitas tentativas. Espere 15 minutos."), status_code=429)
            if status != "ok":
                logger.warning(f"login recusado (origem {origem})")
                return HTMLResponse(pagina_login("Senha ou código incorretos."), status_code=401)
            logger.info(f"login aceito (origem {origem})")
            resp = RedirectResponse("/", status_code=303)
            resp.set_cookie(COOKIE, sid, max_age=SESSAO_S, path="/", secure=True, httponly=True, samesite="strict")
            return resp

        @app.post("/logout", include_in_schema=False)
        def logout(request: Request):
            if mesma_origem(request.headers.get("origin"), request.headers.get("host")):
                portaria.sair(request.cookies.get(COOKIE))
            resp = RedirectResponse("/login", status_code=303)
            resp.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
            return resp

    if voz_estado is not None:
        from .voz import rotas

        app.include_router(rotas(voz_estado, conv, require_token, publicar_voz, espelho=espelho))
        app.state.voz = voz_estado
        app.state.espelho = espelho

    if (fila := getattr(conv.tool_ctx, "redes", None)) is not None:
        from .redes import rotas as rotas_redes

        app.include_router(rotas_redes(fila, require_token))

    if coleta is not None:
        from .painel import rotas as rotas_painel

        app.include_router(rotas_painel(coleta, clientes, require_token))
        app.state.painel = (coleta, clientes)

    @app.get("/health")
    async def health(request: Request):
        if servidor and not logado(request):   # na internet, sem sessão: só se está no ar
            return {"status": "online"}
        return {
            "status": "online",
            "versao": __version__,
            "assistente": settings.assistente,
            "perfil": settings.perfil,
            "capacidades": capacidades(app, settings),
            "hud": {"astro": settings.astro, "sugestoes": settings.sugestoes},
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

    @app.post("/lembretes/{lembrete_id}/adiar", dependencies=[Depends(require_token)])
    async def adiar_lembrete(lembrete_id: int, body: AdiarLembrete):
        """Botão "Adiar" do aviso de lembrete: sem Claude, sem custo."""
        novo = await asyncio.to_thread(conv.tool_ctx.reminders.adiar, lembrete_id, body.minutos)
        if novo is None:
            raise HTTPException(status_code=404, detail="lembrete inexistente")
        return {"ok": True, "id": novo.id, "quando": novo.quando.isoformat(timespec="minutes")}

    @app.get("/costs", dependencies=[Depends(require_token)])
    async def costs():
        return conv.ledger.summary()

    if not servidor:   # o status é do PC; na VM a rota não existe (o HUD esconde o card)
        @app.get("/system/status", dependencies=[Depends(require_token)])
        async def system_status():
            if settings.so_trilhum:   # perfil só Trilhum: não lê o Windows (o HUD ignora o 404 e esconde os medidores)
                raise HTTPException(status_code=404, detail="este JARVIS não lê o sistema")
            mem = psutil.virtual_memory()
            boot = datetime.fromtimestamp(psutil.boot_time())
            return {
                "cpu_percent": psutil.cpu_percent(interval=None),  # nunca bloqueia o laço da API
                "ram_percent": mem.percent,
                "disk_percent": psutil.disk_usage("C:\\").percent,
                "process_count": len(psutil.pids()),
                "uptime_hours": round((datetime.now() - boot).total_seconds() / 3600, 1),
            }

    @app.get("/audit/verify", dependencies=[Depends(require_token)])
    async def audit_verify():
        return {"integra": conv.audit.verify()}

    if agentes is not None:  # Etapa 3: antes do mount do HUD, que pega tudo o que sobrar
        from .agentes import rotas_agentes

        app.include_router(rotas_agentes(agentes, require_token, conv.tool_ctx))

    # HUD buildado (npm run build) servido pela própria API: sem servidor de desenvolvimento.
    # Montado por último, então as rotas acima têm prioridade.
    index = hud_dir / "index.html"
    if index.exists():
        @app.get("/", include_in_schema=False)
        def hud(request: Request):
            # lido a cada acesso: um build novo vale sem reiniciar a API
            page = index.read_text(encoding="utf-8")
            if servidor:   # sem sessão vai para o login; com sessão, a página leva só o aviso do modo, nunca token
                if not logado(request):
                    return RedirectResponse("/login", status_code=303)
                page = page.replace("</head>", "<script>window.__JARVIS_SERVIDOR__=true</script></head>", 1)
                return HTMLResponse(page, headers={"Cache-Control": "no-store"})
            host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
            if host in HOSTS_LOCAIS:  # o build em disco nunca tem o token; ele entra só na resposta
                page = page.replace("</head>", f"<script>window.__JARVIS_TOKEN__={json.dumps(token)}</script></head>", 1)
            return HTMLResponse(page, headers={"Cache-Control": "no-store"})

        app.mount("/", StaticFiles(directory=hud_dir), name="hud")
    else:
        logger.warning(f"HUD não buildado ({index} ausente): rode `npm run build` em jarvis-hud")

    return app
