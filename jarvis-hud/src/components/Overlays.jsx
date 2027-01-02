import { useEffect, useState } from 'react'
import { astroDe } from '../lib/astro.js'
import { NOME } from '../lib/marca.js'
import { ESPERA } from '../lib/atividade.js'

const linhas = (astro, visual) => visual === 'nucleo'
  ? ['Acendendo o núcleo', 'Alinhando as órbitas', 'Conectando ao Claude', 'Sistemas online']
  : [astroDe(astro).abertura, 'Desdobrando a galáxia', 'Conectando ao Claude', 'Sistemas online']

/** Textos da sequência de ignição, sincronizados com o boot do cosmos (~3,2 s). */
export function BootIgnition({ nome = NOME, astro, visual }) {
  const LINES = linhas(astro, visual)
  const [step, setStep] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setStep(s => s + 1), 850)
    return () => clearInterval(id)
  }, [])
  if (step > LINES.length) return null
  return (
    <div className={`boot ${step === LINES.length ? 'boot-out' : ''}`} aria-hidden="true">
      <div className="boot-brand">{nome}</div>
      <div className="boot-line" key={step}>{LINES[Math.min(step, LINES.length - 1)]}</div>
    </div>
  )
}

export function Toasts({ toasts, onDismiss }) {
  return (
    <div className="toasts" role="status" aria-live="assertive">
      {toasts.map(t => (
        <button key={t.id} className={`toast glass toast-${t.kind}`} onClick={() => onDismiss(t.id)} title="Dispensar">
          {t.text}
        </button>
      ))}
    </div>
  )
}

/** Área clicável sobre o sol: abre/fecha a conversa por voz; enquanto ele fala, interrompe. */
export function SunButton({ mode, speaking, onClick, disabled }) {
  const label = speaking ? 'Interromper o JARVIS' : mode === 'active' ? 'Encerrar a conversa' : 'Conversar com o JARVIS'
  return (
    <button className={`sun-hit ${mode === 'active' ? 'active' : ''}`} onClick={onClick} disabled={disabled}
      aria-label={label} title={disabled ? 'Este navegador não tem reconhecimento de voz (use Chrome ou Edge)' : label} />
  )
}

const dica = (mode, astro, visual) => mode === 'off'
  ? `Clique no ${visual === 'nucleo' ? 'núcleo' : astroDe(astro).chamado} para conversar`
  : mode === 'wake' ? 'Diga “Jarvis” para começar' : ''

/** Legenda sob o sol: o que o usuário está dizendo, o que o JARVIS está fazendo, ou uma dica do que fazer. */
export function Caption({ mode, phase, caption, atividade, astro, visual }) {
  let text = caption
  if (!text) {
    if (phase === 'listening') text = 'Ouvindo…'
    else if (phase === 'waiting') text = ESPERA
    else if (phase === 'thinking') text = `${atividade || 'Pensando'}…`
    else if (phase === 'idle') text = dica(mode, astro, visual)
  }
  if (!text) return null
  return (
    <div className={`caption ${caption ? 'live' : ''}`} aria-live="polite">{caption ? `“${caption}”` : text}</div>
  )
}
