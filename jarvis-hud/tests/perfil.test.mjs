import { test } from 'node:test'
import assert from 'node:assert/strict'
import { perfilDe, PERFIL_INICIAL } from '../src/lib/perfil.js'
import { ASTRO } from '../src/lib/astro.js'
import { NOME, SUGESTOES } from '../src/lib/marca.js'

test('sem /health: nome da marca e tudo à mostra', () => {
  assert.equal(PERFIL_INICIAL.nome, NOME)
  assert.equal(PERFIL_INICIAL.versao, '4')
  assert.equal(PERFIL_INICIAL.capacidades.sistema, true)
  assert.equal(PERFIL_INICIAL.capacidades.plano, false)
})

test('nome, versão e capacidades vêm da API', () => {
  const p = perfilDe({ assistente: 'JARVIS-TRILHUM', versao: '5.1.0',
    capacidades: { sistema: false, plano: true, voz: false } })
  assert.equal(p.nome, 'JARVIS-TRILHUM')
  assert.equal(p.versao, '5')
  assert.equal(p.capacidades.sistema, false)
  assert.equal(p.capacidades.plano, true)
  assert.equal(p.capacidades.painel, false)
})

test('API antiga ou campos estranhos não quebram', () => {
  const p = perfilDe({ status: 'online', assistente: '  ', capacidades: { sistema: 'sim', extra: true } })
  assert.equal(p.nome, NOME)
  assert.equal(p.capacidades.sistema, true)
  assert.equal('extra' in p.capacidades, false)
})

test('astro e sugestões vêm do perfil (campo hud do /health)', () => {
  const p = perfilDe({ assistente: 'JARVIS-TRILHUM',
    hud: { astro: 'rochoso', sugestoes: ['O que eu estudo hoje?', '  ', 7, 'Agenda da semana'] } })
  assert.equal(p.astro, 'rochoso')
  assert.deepEqual(p.sugestoes, ['O que eu estudo hoje?', 'Agenda da semana'])
})

test('sem o campo hud, ou com astro desconhecido, fica o padrão', () => {
  assert.equal(PERFIL_INICIAL.astro, ASTRO)
  assert.deepEqual(PERFIL_INICIAL.sugestoes, SUGESTOES)
  const p = perfilDe({ hud: { astro: 'pulsar', sugestoes: [] } })
  assert.equal(p.astro, ASTRO)
  assert.deepEqual(p.sugestoes, SUGESTOES)
})
