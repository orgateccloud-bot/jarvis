// Acesso à API local: token (ordem de origem, pedido uma vez só) e leitura do SSE partido em pedaços. Rode: npm test
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { beforeEach, test } from 'node:test'

const guardado = new Map()
globalThis.localStorage = {
  getItem: k => (guardado.has(k) ? guardado.get(k) : null),
  setItem: (k, v) => { guardado.set(k, String(v)) },
  removeItem: k => { guardado.delete(k) },
}
let pedidos = 0
let resposta = ''
globalThis.window = { prompt: () => { pedidos++; return resposta } }

// import.meta.env só existe no Vite (que também injeta o token de dev por substituição de texto): o teste
// carrega o módulo com o env de um build de produção sem token
const fonte = await readFile(new URL('../src/lib/api.js', import.meta.url), 'utf8')
const modulo = fonte.replaceAll('import.meta.env', '({ DEV: false })')
const { clearToken, getToken, readSSE } = await import(`data:text/javascript,${encodeURIComponent(modulo)}`)

beforeEach(() => {
  guardado.clear()
  delete globalThis.window.__JARVIS_TOKEN__
})

test('token injetado pela API vence o salvo no navegador', () => {
  guardado.set('jarvis-token', 'salvo')
  globalThis.window.__JARVIS_TOKEN__ = 'injetado'
  assert.equal(getToken(), 'injetado')
})

test('sem token injetado usa o salvo; clearToken apaga', () => {
  guardado.set('jarvis-token', 'salvo')
  assert.equal(getToken(), 'salvo')
  clearToken()
  assert.equal(guardado.has('jarvis-token'), false)
})

test('sem token nenhum pede uma vez só por carregamento e guarda a resposta limpa', () => {
  resposta = '  abc123  '
  assert.equal(getToken(), 'abc123')
  assert.equal(guardado.get('jarvis-token'), 'abc123')
  guardado.clear()
  assert.equal(getToken(), '')          // segunda falta: não pede de novo
  assert.equal(pedidos, 1)
})

function corpo(pedacos) {
  const enc = new TextEncoder()
  let i = 0
  let cancelado = false
  return {
    cancelado: () => cancelado,
    body: {
      getReader: () => ({
        read: async () => (i < pedacos.length ? { done: false, value: enc.encode(pedacos[i++]) } : { done: true }),
        cancel: async () => { cancelado = true },
      }),
    },
  }
}

async function ler(res, signal) {
  const out = []
  for await (const ev of readSSE(res, signal)) out.push(ev)
  return out
}

test('SSE: evento partido entre pedaços chega inteiro; keepalive e JSON inválido são ignorados', async () => {
  const res = corpo([': keepalive\n\ndata: {"type":"te', 'xt","data":"oi"}\n\n', 'data: {quebrado\n\ndata: {"type":"done"}\n\n'])
  assert.deepEqual(await ler(res), [{ type: 'text', data: 'oi' }, { type: 'done' }])
  assert.equal(res.cancelado(), true)   // libera a conexão no fim
})

test('SSE: linha sem quebra final fica no buffer e não vira evento pela metade', async () => {
  assert.deepEqual(await ler(corpo(['data: {"type":"text","data":"a"}\n', 'data: {"type":"te'])),
    [{ type: 'text', data: 'a' }])
})

test('SSE: signal abortado para a leitura e cancela o leitor', async () => {
  const ctl = new AbortController()
  ctl.abort()
  const res = corpo(['data: {"type":"text","data":"a"}\n'])
  assert.deepEqual(await ler(res, ctl.signal), [])
  assert.equal(res.cancelado(), true)
})
