// Markdown das respostas: texto do modelo nunca vira HTML ativo (script, link javascript:, atributos). Rode: npm test
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { transformWithOxc } from 'vite'

// o Node não lê JSX: compila com o mesmo Oxc do Vite e importa de um data: URL
const fonte = await readFile(new URL('../src/lib/Markdown.jsx', import.meta.url), 'utf8')
const { code } = await transformWithOxc(fonte, 'Markdown.jsx', { jsx: { runtime: 'automatic' } })
const runtime = import.meta.resolve('react/jsx-runtime')
const modulo = code.replaceAll('"react/jsx-runtime"', JSON.stringify(runtime))
const { default: Markdown } = await import(`data:text/javascript,${encodeURIComponent(modulo)}`)

const html = text => renderToStaticMarkup(createElement(Markdown, { text }))

test('formatação básica vira elementos', () => {
  const out = html('# Título\n\n- **um**\n- `dois`\n\n| a | b |\n|---|---|\n| 1 | 2 |')
  assert.match(out, /<h3>Título<\/h3>/)
  assert.match(out, /<li><strong>um<\/strong><\/li><li><code>dois<\/code><\/li>/)
  assert.match(out, /<th>a<\/th>.*<td>2<\/td>/)
})

test('<script> e HTML cru saem como texto escapado', () => {
  const out = html('oi <script>alert(1)</script> <img src=x onerror=alert(1)>')
  assert.doesNotMatch(out, /<script|<img/)
  assert.match(out, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/)
})

test('link javascript: não vira âncora clicável', () => {
  const out = html('[clique](javascript:alert(1)) e <a href="javascript:alert(1)">x</a>')
  assert.doesNotMatch(out, /<a[\s>]/)
  assert.doesNotMatch(out, /<[a-z]+[^>]*\shref=/)    // nenhum elemento com href (o texto escapado pode conter "href=")
  assert.match(out, /&lt;a href=&quot;javascript/)
})

test('código e tabela com HTML continuam escapados', () => {
  const out = html('```\n<script>x()</script>\n```\n\n| <b onclick=x> |\n|---|')
  assert.doesNotMatch(out, /<script|<b /)
  assert.match(out, /<pre><code>&lt;script&gt;/)
})

test('texto vazio ou indefinido não quebra', () => {
  assert.equal(html(''), '<div class="md"></div>')
  assert.equal(html(undefined), '<div class="md"></div>')
})
