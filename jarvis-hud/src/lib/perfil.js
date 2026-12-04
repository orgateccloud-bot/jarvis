import { NOME } from './marca.js'

// Capacidades que valem enquanto o /health não responde (ou numa API antiga, sem o campo): tudo à mostra.
const PADRAO = { voz: false, sistema: true, painel: false, agentes: false, plano: false }

/** Perfil deste JARVIS a partir do /health: nome, versão e o que ele tem, para ligar cards e botões. */
export function perfilDe(health) {
  const cap = health && typeof health.capacidades === 'object' && health.capacidades ? health.capacidades : {}
  const capacidades = { ...PADRAO }
  for (const k of Object.keys(PADRAO)) if (typeof cap[k] === 'boolean') capacidades[k] = cap[k]
  const nome = typeof health?.assistente === 'string' && health.assistente.trim() ? health.assistente.trim() : NOME
  const versao = typeof health?.versao === 'string' ? health.versao.split('.')[0] : '4'
  return { nome, versao, capacidades }
}

export const PERFIL_INICIAL = perfilDe(null)
