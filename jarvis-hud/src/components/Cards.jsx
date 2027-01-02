import { Contador, Ring, Sparkline } from './Gauges.jsx'
import { AREA_LABEL, MODEL_TO_TIER, ROUTE_LABEL, ROUTE_TO_TIER, TIERS } from '../lib/tiers.js'
import { faixa } from '../lib/contador.js'
import { useCard } from '../hooks/useCards.js'

const COR_DA_FAIXA = ['var(--aurora-3)', 'var(--warn)', 'var(--danger)']
const FAIXA_DO_CUSTO = { economia: 1, teto: 2 }
const level = v => COR_DA_FAIXA[faixa(v)]
const usd = v => `US$ ${(v ?? 0).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
const pct = v => `${(v ?? 0).toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`
const inteiro = v => String(Math.round(v))
const inteiroPct = v => `${Math.round(v)}%`
const usd4 = v => `US$ ${(v ?? 0).toFixed(4).replace('.', ',')}`

// Minimizado, o card fica só com o título (e o `aside`, que já resume o conteúdo). A chave é o `id` ou o título.
export function Card({ title, aside, children, className = '', id }) {
  const { minimizado, alternar } = useCard(id || title)
  return (
    <section className={`card glass ${className} ${minimizado ? 'minimizado' : ''}`}>
      <header className="card-head">
        <h2>{title}</h2>
        <div className="card-acoes">
          {aside}
          <button type="button" className="card-min" onClick={alternar} aria-expanded={!minimizado}
            aria-label={minimizado ? `Mostrar o card ${title}` : `Minimizar o card ${title}`}
            title={minimizado ? 'Mostrar' : 'Minimizar'}>
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2"
              strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
          </button>
        </div>
      </header>
      {!minimizado && children}
    </section>
  )
}

export function VitalsCard({ vitals, history }) {
  const items = [
    ['CPU', vitals?.cpu_percent],
    ['RAM', vitals?.ram_percent],
    ['Disco', vitals?.disk_percent],
  ]
  return (
    <Card title="Sistema" aside={vitals && <span className="muted mono">{vitals.uptime_hours?.toFixed(1)} h ligado</span>}>
      <div className="vitals">
        {items.map(([label, v]) => (
          <div className="vital" key={label}>
            <Ring value={v} size={58} color={level(v ?? 0)} faixa={faixa(v ?? 0)} label={label}>
              <span className="mono ring-num"><Contador valor={v} formato={inteiro} /></span>
            </Ring>
            <span className="vital-label">{label}</span>
          </div>
        ))}
      </div>
      <div className="spark-row">
        <span className="muted">CPU</span><Sparkline data={history.cpu} color="#4D7CFF" />
      </div>
      <div className="spark-row">
        <span className="muted">RAM</span><Sparkline data={history.ram} color="#0EA5E9" />
      </div>
    </Card>
  )
}

// `uso`: o custo do último turno sobe no canto do card. Fica no `aside`, que não remonta ao minimizar: não repete.
export function CostCard({ costs, uso }) {
  const usoPct = costs?.uso_pct ?? 0
  const color = costs?.estado === 'teto' ? 'var(--danger)' : costs?.estado === 'economia' ? 'var(--warn)' : 'var(--aurora-2)'
  const estado = { normal: 'Normal', economia: 'Economia', teto: 'Teto atingido' }[costs?.estado] || '—'
  return (
    <Card title="Custo Claude" aside={
      <>
        {uso?.custo_usd > 0 && <span key={uso.audit_hash} className="custo-sobe mono">+{usd4(uso.custo_usd)}</span>}
        <span className={`badge badge-${costs?.estado || 'normal'}`}>{estado}</span>
      </>
    }>
      <div className="cost">
        <Ring value={usoPct} size={92} stroke={6} color={color} faixa={FAIXA_DO_CUSTO[costs?.estado] || 0} label="Uso do teto mensal">
          <span className="mono ring-big"><Contador valor={costs?.uso_pct} formato={inteiroPct} /></span>
          <span className="ring-sub">do teto</span>
        </Ring>
        <dl className="kv">
          <div><dt>Mês</dt><dd className="mono"><Contador valor={costs?.mes_usd} formato={usd} /></dd></div>
          <div><dt>Teto</dt><dd className="mono">{usd(costs?.teto_usd)}</dd></div>
          <div><dt>Hoje</dt><dd className="mono"><Contador valor={costs?.hoje_usd} formato={usd} /></dd></div>
          <div><dt>Cache</dt><dd className="mono">{costs ? `${costs.cache_hit_pct}%` : '—'}</dd></div>
        </dl>
      </div>
      <p className="muted small">{costs ? `${costs.turnos_claude_mes} turnos com o Claude neste mês` : 'Aguardando o núcleo…'}</p>
      <Telemetria t={costs?.telemetria} teto={costs?.teto_usd} />
    </Card>
  )
}

// Custo do mês por modelo, projeção para o fim do mês e a fatia real do Fable contra a meta.
function Telemetria({ t, teto }) {
  if (!t?.por_modelo?.length) return null
  const passa = teto && t.projecao_mes_usd > teto
  const fable = t.fable
  return (
    <div className="tele" aria-label="Telemetria de custos por modelo">
      <ul className="tele-modelos">
        {t.por_modelo.map(m => {
          const tier = TIERS[MODEL_TO_TIER[m.modelo]]
          return (
            <li key={m.modelo} title={`${m.requisicoes} chamadas · média ${usd(m.media_usd)} por chamada`}>
              <span className="tele-nome">{tier?.label || m.modelo}</span>
              <span className="tele-barra" aria-hidden="true">
                <span style={{ width: `${m.fatia_custo_pct}%`, background: tier?.ui || 'var(--aurora-2)' }} />
              </span>
              <span className="mono tele-valor">{usd(m.custo_usd)}</span>
              <span className="mono tele-pct">{pct(m.fatia_custo_pct)}</span>
            </li>
          )
        })}
      </ul>
      <dl className="kv">
        <div>
          <dt>Projeção do mês</dt>
          <dd className="mono" style={passa ? { color: 'var(--warn)' } : undefined}>{usd(t.projecao_mes_usd)}</dd>
        </div>
        <div title={`Fatia real das chamadas que foram ao Fable; meta: ${fable.meta_pct}%`}>
          <dt>Fable · meta {pct(fable.meta_pct)}</dt>
          <dd className="mono">{pct(fable.fatia_req_pct)} das chamadas</dd>
        </div>
      </dl>
    </div>
  )
}

// Saudação, alertas e lembretes: ficam aqui, fora da conversa, com o mais novo em cima.
// Avisos com ação (I1): os botões somem depois do clique e dão lugar à frase do que foi feito.
export function AvisosCard({ avisos, onLimpar, onAcao, ocupado = false }) {
  return (
    <Card title="Avisos" className="avisos" aside={avisos.length > 0 && (
      <>
        <span key={avisos.length} className={`avisos-conta mono nivel-${avisos[0].nivel}`} title={avisos.length === 1 ? '1 aviso' : `${avisos.length} avisos`}>{avisos.length}</span>
        <button type="button" className="card-min" onClick={onLimpar} aria-label="Limpar os avisos" title="Limpar os avisos">
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2"
            strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12" /></svg>
        </button>
      </>
    )}>
      {avisos.length ? (
        <ol className="avisos-lista" aria-live="polite" aria-label="Avisos do JARVIS">
          {avisos.map(a => (
            <li key={a.id} className={`aviso nivel-${a.nivel}`}>
              <span className="aviso-meta">
                <span className="aviso-dot" aria-hidden="true" />
                {a.titulo}
                <time className="mono">{a.hora}</time>
              </span>
              <p>{a.texto}</p>
              {a.feito ? (
                <p className="aviso-feito">{a.feito}</p>
              ) : a.acoes?.length > 0 && onAcao && (
                <div className="aviso-acoes">
                  {a.acoes.map(acao => {
                    const travado = ocupado && acao.tipo === 'perguntar' // o turno anterior ainda está correndo
                    return (
                      <button key={acao.rotulo} type="button" className="aviso-acao" disabled={travado}
                        title={travado ? 'Espere a resposta atual' : acao.tipo === 'perguntar' ? acao.texto : undefined}
                        onClick={() => onAcao(a, acao)}>
                        {acao.rotulo}
                      </button>
                    )
                  })}
                </div>
              )}
            </li>
          ))}
        </ol>
      ) : (
        <p className="muted small">Nenhum aviso. A saudação, os alertas e os lembretes aparecem aqui.</p>
      )}
    </Card>
  )
}

export function NeuralCard({ neural }) {
  const tierKey = ROUTE_TO_TIER[neural?.rota] || 'regras'
  const t = TIERS[tierKey]
  const uso = neural?.uso
  return (
    <Card title="Neural" className="neural" aside={neural && <span className="chip" style={{ '--chip': t.ui }}>{t.label}</span>}>
      {neural ? (
        <>
          <dl className="kv kv-wide">
            <div><dt>Camada</dt><dd>{ROUTE_LABEL[neural.rota] || '—'}</dd></div>
            <div><dt>Modelo</dt><dd className="mono">{uso?.modelo || neural.modelo}</dd></div>
            <div className="kv-estrela"><dt>Estrela</dt><dd>{t.classe} · <span className="mono">{t.temp.toLocaleString('pt-BR')} K</span></dd></div>
            {neural.effort && <div><dt>Esforço</dt><dd className="mono">{neural.effort}</dd></div>}
            {neural.area && <div><dt>Área</dt><dd>{AREA_LABEL[neural.area] || neural.area}</dd></div>}
          </dl>
          <div className="thought" aria-label="Pensamento do modelo">
            <span className="thought-label">pensamento</span>
            <p>{neural.thinking ? neural.thinking.slice(-360) : <span className="muted">{neural.motivo}</span>}</p>
          </div>
          {uso && (
            <div className="turn mono">
              <span>{usd4(uso.custo_usd)}</span>
              <span>{uso.entrada}↑ {uso.saida}↓</span>
              <span>cache {uso.cache_read}</span>
              <span title={uso.audit_hash}>#{uso.audit_hash?.slice(0, 8)}</span>
            </div>
          )}
        </>
      ) : (
        <p className="muted">Nenhum turno ainda. A camada, o modelo e o pensamento aparecem aqui em tempo real.</p>
      )}
    </Card>
  )
}
