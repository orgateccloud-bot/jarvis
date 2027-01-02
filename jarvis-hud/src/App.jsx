import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import CosmosScene from './cosmos/CosmosScene.jsx'
import { ANEL, ANEL_CONVERSA } from './cosmos/nucleo.js'
import { SPIKE, VISUAL } from './spike/params.js'
import { alvoSol } from './spike/arranjo.js'
import './spike/spike.css'
import './styles/nucleo.css'
import TopBar from './components/TopBar.jsx'
import { AvisosCard, CostCard, NeuralCard, VitalsCard } from './components/Cards.jsx'
import { ClienteCard, TributarioCard } from './components/FiscalCards.jsx'
import Transcript from './components/Transcript.jsx'
import CommandDock from './components/CommandDock.jsx'
import { BootIgnition, Caption, SunButton, Toasts } from './components/Overlays.jsx'
import { useJarvis } from './hooks/useJarvis.js'
import { usePainelFiscal } from './hooks/usePainelFiscal.js'

// experimento do modo palco (?holo=1, só no npm run dev): fora do bundle principal
const HoloSpike = lazy(() => import('./spike/HoloSpike.jsx'))
import { useConversation } from './hooks/useConversation.js'
import { useVozLocal } from './hooks/useVozLocal.js'
import { CardsContexto, useCardsMinimizados } from './hooks/useCards.js'
import { FASE_DO_SERVICO, avisoDaVoz, intervaloDaSilaba, silaba } from './lib/voice/servico.js'
import { ROUTE_TO_TIER, TIERS } from './lib/tiers.js'
import { fraseAdiado } from './lib/avisos.js'
import { postJson } from './lib/api.js'

// endereço da API, que também serve o HUD (no npm run dev a porta é a do Vite, então vale a da API principal)
const API_ENDERECO = import.meta.env.DEV ? '127.0.0.1:8000' : window.location.host || '127.0.0.1:8000'

const REST_AFTER_MS = 30000 // depois de 30 s em espera, o sol volta a ser o Sol (G2V)

export default function App() {
  const sayRef = useRef(null)
  const vozEventoRef = useRef(null)
  const j = useJarvis({
    // avisos e lembretes falados (a voz respeita o modo mudo; com a voz local, quem fala é o serviço)
    onProactive: ev => { if (ev.falar) sayRef.current?.(ev.texto) },
    onVoz: estado => vozEventoRef.current?.(estado),
  })
  // Etapa 2: com JARVIS_VOZ_LOCAL=1 o serviço local é o dono do microfone e do alto-falante (Decisão A)
  const vozLocal = useVozLocal({ online: j.online, authOk: j.authOk })
  useEffect(() => { vozEventoRef.current = vozLocal.aoEvento }, [vozLocal.aoEvento])
  const aviso = avisoDaVoz(vozLocal.voz, vozLocal.doHud)
  // painel fiscal (perfil tributario): sem a capacidade, o hook não consulta a API
  const fiscal = usePainelFiscal({ online: j.online && j.perfil.capacidades.painel, authOk: j.authOk })
  const { sendMessage, energyRef, approve, pushToast, marcarAviso } = j
  const [mode, setMode] = useState('auto')
  const [panelsOpen, setPanelsOpen] = useState(false)
  const cards = useCardsMinimizados()
  const [resting, setResting] = useState(true)
  const devStats = useRef(null) // só em dev: expõe window.__cosmosStill para capturas determinísticas

  // SPIKE: modo palco (tecla P ou window.__spikePalco), tamanho da tela para posicionar sol e painel e
  // troca de variante sem recarregar (window.__spikeSet({ holo, sunR, flameAbs })) para medição pareada
  const [palco, setPalco] = useState(false)
  const [view, setView] = useState(() => ({ W: window.innerWidth, H: window.innerHeight }))
  const [sp, setSp] = useState(() => ({ ...SPIKE }))
  useEffect(() => { document.documentElement.classList.toggle('holo-on', sp.holo) }, [sp.holo])
  useEffect(() => {
    const onResize = () => setView({ W: window.innerWidth, H: window.innerHeight })
    const onKey = e => {
      if (SPIKE.holo && (e.key === 'p' || e.key === 'P') && !e.target.closest?.('input, textarea')) setPalco(v => !v)
    }
    if (import.meta.env.DEV) {
      window.__spikePalco = v => setPalco(Boolean(v))
      window.__spikeSet = novo => {
        Object.assign(SPIKE, novo) // o cosmos lê SPIKE.flameAbs a cada quadro
        setSp({ ...SPIKE })
      }
    }
    window.addEventListener('resize', onResize)
    window.addEventListener('keydown', onKey)
    return () => {
      delete window.__spikePalco
      delete window.__spikeSet
      window.removeEventListener('resize', onResize)
      window.removeEventListener('keydown', onKey)
    }
  }, [])
  // visual "núcleo": o anel encolhe e sobe quando há conversa, para não disputar com o texto
  const nucleo = VISUAL === 'nucleo'
  const emConversa = j.messages.some(m => m.role === 'user')
  useEffect(() => {
    const html = document.documentElement.classList
    html.toggle('visual-nucleo', nucleo)
    html.toggle('em-conversa', nucleo && emConversa)
  }, [nucleo, emConversa])
  const sun = useMemo(
    () => nucleo ? (emConversa ? ANEL_CONVERSA : ANEL) : alvoSol({ palco: sp.holo && palco, W: view.W, H: view.H, r: sp.sunR, y: sp.sunY }),
    [palco, view, sp.holo, sp.sunR, sp.sunY, nucleo, emConversa],
  )

  const send = useCallback((text, opts = {}) => {
    const msg = mode === 'auto' ? text : `/${mode} ${text}`
    setResting(false)
    return sendMessage(msg, { display: text, mode: mode === 'auto' ? null : mode, ...opts })
  }, [mode, sendMessage])

  // Botão de um aviso (I1): "perguntar" vira um turno comum; "adiar" reagenda o lembrete na API, sem Claude.
  const agirAviso = useCallback(async (aviso, acao) => {
    if (acao.tipo === 'perguntar') {
      marcarAviso(aviso.id, 'Perguntado')
      send(acao.texto)
      return
    }
    try {
      const r = await postJson(`/lembretes/${acao.lembrete_id}/adiar`, { minutos: acao.minutos || 10 })
      marcarAviso(aviso.id, fraseAdiado(r.quando))
    } catch (e) {
      pushToast(`Não consegui adiar o lembrete: ${e.message}`, 'danger')
    }
  }, [send, marcarAviso, pushToast])

  const externo = vozLocal.ativo ? { estado: vozLocal.voz.estado, comando: vozLocal.comando } : null
  const conv = useConversation({ send, approve, energyRef, busy: j.busy, externo })

  // com o serviço falando, nenhum texto chega ao HUD: a onda do astro pulsa em ritmo de sílaba (simulação)
  const servicoFalando = externo?.estado === 'falando'
  useEffect(() => {
    if (!servicoFalando) return
    let timer = 0
    const pulsar = () => {
      energyRef.current = silaba()
      timer = setTimeout(pulsar, intervaloDaSilaba())
    }
    pulsar()
    return () => clearTimeout(timer)
  }, [servicoFalando, energyRef])
  const { say, ask, stop, clearApproval, error: voiceError } = conv
  useEffect(() => { sayRef.current = say }, [say])

  // texto digitado segue o mesmo caminho da voz (e é falado se a voz estiver ligada)
  const decide = useCallback((id, ok) => { clearApproval(); approve(id, ok) }, [clearApproval, approve])

  // Esc interrompe a fala
  useEffect(() => {
    const onKey = e => { if (e.key === 'Escape') stop() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [stop])

  useEffect(() => { if (voiceError) pushToast(voiceError, 'danger') }, [voiceError, pushToast])

  useEffect(() => { document.title = j.perfil.nome }, [j.perfil.nome])

  // fase visual: a voz manda quando está falando; senão o stream; senão a escuta. A espera de aprovação aparece mesmo
  // com o serviço de voz ativo, menos enquanto ele fala a pergunta
  const faseServico = externo && FASE_DO_SERVICO[externo.estado]
  const phase = j.phase === 'waiting' && faseServico !== 'speaking' ? 'waiting'
    : faseServico || (conv.speaking ? 'speaking'
      : j.phase !== 'idle' ? j.phase
        : conv.mode === 'active' ? 'listening' : 'idle')

  // o sol mantém a classe de quem respondeu e, em repouso, volta a G2V
  useEffect(() => {
    if (phase !== 'idle') return
    const id = setTimeout(() => setResting(true), REST_AFTER_MS)
    return () => clearTimeout(id)
  }, [phase, j.neural])

  const activeTier = resting ? 'regras' : ROUTE_TO_TIER[j.neural?.rota] || 'regras'
  const alert = j.alertFlash || j.costs?.estado === 'teto'
  const uiTier = alert ? 'alerta' : activeTier

  return (
    <>
      <CosmosScene linhas visual={VISUAL} state={phase} tier={activeTier} alert={alert} energyRef={energyRef} sun={sun} astro={j.perfil.astro}
        statsRef={import.meta.env.DEV ? devStats : undefined} />
      <SunButton mode={conv.mode} speaking={conv.speaking} onClick={conv.toggle} disabled={!conv.supported.listen} />
      <Caption mode={conv.mode} phase={phase} caption={conv.caption} atividade={j.atividade} astro={j.perfil.astro}
        visual={VISUAL} />
      <BootIgnition nome={j.perfil.nome} astro={j.perfil.astro} visual={VISUAL} />
      <div className={`app ${sp.holo ? 'holo' : ''}`} style={{ '--tier': TIERS[uiTier].ui }}>
        <TopBar
          phase={phase} convMode={conv.mode} tier={uiTier} online={j.online}
          muted={conv.muted} onToggleMute={conv.toggleMute}
          wake={conv.wakeEnabled} onToggleWake={conv.toggleWake} voiceSupported={conv.supported.listen}
          bargeIn={conv.bargeIn} onToggleBargeIn={conv.toggleBargeIn}
          panelsOpen={panelsOpen} onTogglePanels={() => setPanelsOpen(o => !o)}
          cardsMinimizados={cards.todosMinimizados} onToggleCards={cards.alternarTodosCards}
          podeLimpar={j.messages.length > 0} onLimpar={j.limparTela}
          nome={j.perfil.nome} versao={j.perfil.versao}
        />
        {j.online === false && (
          <div className="offline glass" role="alert">
            <strong>Núcleo offline.</strong> A API do {j.perfil.nome} não responde em {API_ENDERECO}.
            Rode <code>start-jarvis.bat</code> (ou <code>.venv\Scripts\python -m jarvis</code>) — o HUD reconecta sozinho.
          </div>
        )}
        {j.online && j.authOk && aviso && (
          <div className="offline glass" role="alert">
            <strong>{aviso.titulo}</strong> {aviso.texto}{' '}
            <button className="chip" type="button"
              onClick={aviso.acao === 'pegar' ? vozLocal.pegarMicrofone : vozLocal.devolver}>
              {aviso.botao}
            </button>
          </div>
        )}
        {j.online && !j.authOk && (
          <div className="offline glass" role="alert">
            <strong>Token recusado.</strong> O HUD não tem o token da API.
            Abra o HUD pelo endereço da API (<code>http://{API_ENDERECO}</code>), que entrega o token sozinho.
          </div>
        )}
        <div className="stage">
          <CardsContexto.Provider value={cards}>
            <div className={`panels ${panelsOpen ? 'open' : ''}`}>
              {j.perfil.capacidades.painel ? (
                <aside className="side side-left" aria-label="Tributário e cliente">
                  <TributarioCard painel={fiscal.tributario} erro={fiscal.erro} atualizando={fiscal.atualizando}
                    onAtualizar={fiscal.atualizarAgora} />
                  <ClienteCard clientes={fiscal.clientes} clienteId={fiscal.clienteId} onEscolher={fiscal.escolher}
                    cliente={fiscal.cliente} erro={fiscal.erro} />
                </aside>
              ) : (
                <aside className="side side-left" aria-label="Sistema e custos">
                  {j.perfil.capacidades.sistema && <VitalsCard vitals={j.vitals} history={j.history} />}
                  <CostCard costs={j.costs} uso={j.neural?.uso} />
                </aside>
              )}
              <aside className="side side-right" aria-label="Avisos e estado neural">
                <AvisosCard avisos={j.avisos} onLimpar={j.limparAvisos} onAcao={agirAviso} ocupado={j.busy} />
                <NeuralCard neural={j.neural} />
                {j.perfil.capacidades.painel && j.perfil.capacidades.sistema &&
                  <VitalsCard vitals={j.vitals} history={j.history} />}
                {j.perfil.capacidades.painel && <CostCard costs={j.costs} uso={j.neural?.uso} />}
              </aside>
            </div>
          </CardsContexto.Provider>
          <main className="center">
            <Transcript messages={j.messages} onDecide={decide} />
            <CommandDock
              onSend={ask} busy={j.busy} mode={mode} onMode={setMode}
              convMode={conv.mode} onToggleConversation={conv.toggle}
              voiceSupported={conv.supported.listen} showSuggestions={!j.messages.some(m => m.role === 'user')}
              escolheModelo={!j.perfil.capacidades.plano} nome={j.perfil.nome} sugestoes={j.perfil.sugestoes}
            />
          </main>
        </div>
      </div>
      {sp.holo && (
        <Suspense fallback={null}>
          <HoloSpike vitals={j.vitals} history={j.history} palco={palco} view={view} />
        </Suspense>
      )}
      <Toasts toasts={j.toasts} onDismiss={j.dismissToast} />
    </>
  )
}
