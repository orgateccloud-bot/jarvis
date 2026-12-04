// Avisos proativos no card do lado direito, fora da conversa. Rode: npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { MAX_AVISOS, acoesValidas, acrescentarAviso, fraseAdiado, marcarFeito, novoAviso } from '../src/lib/avisos.js'

test('o evento vira aviso com a hora da chegada', () => {
  const ev = { kind: 'saudacao', nivel: 'aviso', titulo: 'Bom dia', texto: 'Bom dia, Senhor. Sistemas online.' }
  assert.deepEqual(novoAviso(ev, 'a1', new Date(2026, 10, 2, 8, 5)), {
    id: 'a1', kind: 'saudacao', nivel: 'aviso', titulo: 'Bom dia', texto: 'Bom dia, Senhor. Sistemas online.', hora: '08:05',
    acoes: [], feito: null,
  })
})

test('sem nível, título ou texto, o aviso usa o padrão', () => {
  const a = novoAviso({ kind: 'lembrete' }, 'a2', new Date(2026, 10, 2, 14, 30))
  assert.equal(a.nivel, 'info')
  assert.equal(a.titulo, 'Aviso')
  assert.equal(a.texto, '')
})

test('o mais novo fica em cima e a lista guarda só os últimos', () => {
  let lista = []
  for (let i = 0; i < MAX_AVISOS + 5; i++) lista = acrescentarAviso(lista, { id: i })
  assert.equal(lista.length, MAX_AVISOS)
  assert.equal(lista[0].id, MAX_AVISOS + 4)
  assert.equal(lista.at(-1).id, 5)
  assert.deepEqual(acrescentarAviso([{ id: 1 }], { id: 2 }, 1), [{ id: 2 }])
})

test('o aviso guarda só as ações que o HUD sabe executar', () => {
  const ver = { rotulo: 'Ver processos', tipo: 'perguntar', texto: 'Quais processos estão usando mais memória agora?' }
  const adiar = { rotulo: 'Adiar 10 min', tipo: 'adiar', lembrete_id: 7, minutos: 10 }
  const ev = { kind: 'alerta_ram', acoes: [ver, adiar, { rotulo: 'X', tipo: 'apagar' }, { tipo: 'perguntar', texto: 'oi' },
    { rotulo: 'Vazio', tipo: 'perguntar', texto: '  ' }, { rotulo: 'Sem id', tipo: 'adiar' }, null] }
  assert.deepEqual(novoAviso(ev, 'a3').acoes, [ver, adiar])
  assert.deepEqual(acoesValidas(undefined), [])
  assert.deepEqual(acoesValidas('x'), [])
})

test('depois do clique, o aviso troca os botões pela frase', () => {
  const lista = [{ id: 'a', feito: null }, { id: 'b', feito: null }]
  assert.deepEqual(marcarFeito(lista, 'b', 'Perguntado'), [{ id: 'a', feito: null }, { id: 'b', feito: 'Perguntado' }])
  assert.equal(fraseAdiado('2026-12-04T14:40'), 'Adiado para 14:40')
  assert.equal(fraseAdiado('lixo'), 'Adiado')
})
