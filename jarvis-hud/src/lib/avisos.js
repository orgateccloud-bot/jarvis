// Avisos proativos (02/11/2026): saudação, alertas e lembretes saem da conversa e vão para o card Avisos,
// no lado direito; o centro da tela fica só com a conversa.

export const MAX_AVISOS = 20

const doisDigitos = n => String(n).padStart(2, '0')
const horaDe = d => `${doisDigitos(d.getHours())}:${doisDigitos(d.getMinutes())}`

// Avisos com ação (I1, pacote C): só os tipos que o HUD sabe executar viram botão.
// perguntar: vira um turno comum com o texto; adiar: POST /lembretes/{id}/adiar, sem Claude.
export function acoesValidas(acoes) {
  if (!Array.isArray(acoes)) return []
  return acoes.filter(a => a && typeof a.rotulo === 'string' && a.rotulo && (
    (a.tipo === 'perguntar' && typeof a.texto === 'string' && a.texto.trim()) ||
    (a.tipo === 'adiar' && Number.isInteger(a.lembrete_id))
  ))
}

/** Evento de /events → aviso do card. A hora é a da chegada no HUD. */
export function novoAviso(ev, id, agora = new Date()) {
  return {
    id,
    kind: ev.kind,
    nivel: ev.nivel || 'info',
    titulo: ev.titulo || 'Aviso',
    texto: ev.texto || '',
    hora: horaDe(agora),
    acoes: acoesValidas(ev.acoes),
    feito: null, // depois do clique, os botões dão lugar a esta frase
  }
}

/** Troca os botões do aviso pela frase do que foi feito. */
export function marcarFeito(lista, id, feito) {
  return lista.map(a => (a.id === id ? { ...a, feito } : a))
}

/** Frase depois de adiar: "Adiado para 14:40". `quando` vem da API em ISO local. */
export function fraseAdiado(quando) {
  const d = new Date(quando)
  return Number.isNaN(d.getTime()) ? 'Adiado' : `Adiado para ${horaDe(d)}`
}

/** O mais novo fica em cima; guarda só os últimos `max`. */
export function acrescentarAviso(lista, aviso, max = MAX_AVISOS) {
  return [aviso, ...lista].slice(0, max)
}
