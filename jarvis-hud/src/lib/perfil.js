import { ASTROS, ASTRO } from './astro.js'
import { NOME, SUGESTOES } from './marca.js'

// Capacidades que valem enquanto o /health não responde (ou numa API antiga, sem o campo): tudo à mostra.
const PADRAO = { voz: false, sistema: true, painel: false, agentes: false, plano: false }

const CHAVE = 'jarvis.hud'   // o último perfil visto: o próximo boot já abre com o astro e o nome certos

/** Astro e sugestões do perfil (campo hud do /health); o que faltar ou vier estranho fica com o padrão. */
function hudDe(hud) {
  const astro = typeof hud?.astro === 'string' && ASTROS[hud.astro] ? hud.astro : ASTRO
  const lista = Array.isArray(hud?.sugestoes) ? hud.sugestoes.filter(s => typeof s === 'string' && s.trim()) : []
  return { astro, sugestoes: lista.length ? lista.slice(0, 6).map(s => s.trim()) : SUGESTOES }
}

/** Perfil deste JARVIS a partir do /health: nome, versão, astro, sugestões e o que ele tem, para ligar cards e botões. */
export function perfilDe(health) {
  const cap = health && typeof health.capacidades === 'object' && health.capacidades ? health.capacidades : {}
  const capacidades = { ...PADRAO }
  for (const k of Object.keys(PADRAO)) if (typeof cap[k] === 'boolean') capacidades[k] = cap[k]
  const nome = typeof health?.assistente === 'string' && health.assistente.trim() ? health.assistente.trim() : NOME
  const versao = typeof health?.versao === 'string' ? health.versao.split('.')[0] : '4'
  return { nome, versao, capacidades, ...hudDe(health?.hud) }
}

function armazenamento() {
  try { return globalThis.localStorage ?? null } catch { return null }
}

/** Guarda nome, astro e sugestões do perfil para o próximo boot (antes de o /health responder). */
export function lembrarPerfil(perfil) {
  try { armazenamento()?.setItem(CHAVE, JSON.stringify({ assistente: perfil.nome, hud: perfil })) } catch { /* sem armazenamento */ }
}

function lembrado() {
  try {
    const salvo = JSON.parse(armazenamento()?.getItem(CHAVE) || 'null')
    return salvo && typeof salvo === 'object' ? { assistente: salvo.assistente, hud: salvo.hud } : null
  } catch { return null }
}

export const PERFIL_INICIAL = perfilDe(lembrado())
