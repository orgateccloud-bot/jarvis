import { useEffect, useRef } from 'react'
import { VERT, fragDoAstro } from './shaders.js'
import { fragDoNucleo } from './nucleo.js'
import { fpsAlvo, proximoQuadro, pulsoDaEspera } from './pacing.js'
import { TIERS, hexToRgb } from '../lib/tiers.js'
import { ASTRO, astroDe } from '../lib/astro.js'
import { TRANSICAO_MS, flameLim } from '../spike/params.js'

const SOL_MAIN = { x: 0, y: 0.13, r: 0.105 }
const easeInOutCubic = p => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2)

function shader(gl, type, src) {
  const s = gl.createShader(type)
  gl.shaderSource(s, src)
  gl.compileShader(s) // o status só é lido depois de pronto, para não bloquear a página
  return s
}

const lerp = (a, b, k) => a + (b - a) * k

// textura 256² de ruído aleatório determinístico (mulberry32), base de todo o fbm do shader
function noiseTexture(gl) {
  let seed = 0x9e3779b9
  const rnd = () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
  const data = new Uint8Array(256 * 256)
  for (let i = 0; i < data.length; i++) data[i] = Math.floor(rnd() * 256)
  const tex = gl.createTexture()
  gl.bindTexture(gl.TEXTURE_2D, tex)
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1)
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, 256, 256, 0, gl.RED, gl.UNSIGNED_BYTE, data)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT)
  return tex
}

/**
 * Cosmos em tela cheia atrás da interface: universo em expansão, galáxia espiral e o astro do centro
 * (sol flamejante no JARVIS principal, um planeta nos outros; ver lib/astro.js).
 *
 * state: 'idle' | 'listening' | 'thinking' | 'speaking' | 'waiting' (esperando uma aprovação)
 * tier: chave de TIERS (regras | simples | media | complexa) — define a classe estelar do sol (ou da luz do planeta)
 * alert: tinge de classe M e dispara a ejeção de massa coronal (no planeta, a aurora)
 * energyRef: ref 0..1 "chutado" a cada trecho/palavra; decai sozinho
 * statsRef: opcional, recebe { fps, scale } para diagnóstico
 * astro: chave de ASTROS; o padrão é o deste JARVIS (a bancada troca por ?astro=)
 * linhas: linhas de luz em órbita do astro (o HUD liga; na bancada, ?linhas=1)
 * visual: 'cosmos' (astro e galáxia) ou 'nucleo' (anel e partículas, cosmos/nucleo.js)
 */
export default function CosmosScene({ state = 'idle', tier = 'regras', alert = false, energyRef, statsRef, sun = SOL_MAIN,
  astro = ASTRO, linhas = false, visual = 'cosmos' }) {
  const canvasRef = useRef(null)
  const target = useRef({ state, tier, alert, sun })
  // o laço de animação lê target a cada quadro; atualizar depois do render (regra react-hooks/refs)
  useEffect(() => { target.current = { state, tier, alert, sun } }, [state, tier, alert, sun])

  useEffect(() => {
    const canvas = canvasRef.current
    const gl = canvas.getContext('webgl2', { antialias: false, alpha: false, powerPreference: 'high-performance' })
    if (!gl) {
      canvas.classList.add('cosmos-fallback')
      return
    }
    const names = ['uRes', 'uTime', 'uExpand', 'uSpin', 'uListen', 'uThink', 'uSpeak', 'uEnergy',
      'uAlert', 'uBoot', 'uTemp', 'uGiant', 'uTint', 'uSun', 'uSunR', 'uFlameLim', 'uWave']
    // recursos de GPU: criados na montagem e recriados do zero no webglcontextrestored
    let vs, fs, prog, buf, tex, parallel
    let U = null
    let ready = false
    let failed = false
    let lost = false
    const createResources = () => {
      canvas.classList.add('cosmos-fallback') // gradiente enquanto o shader compila
      vs = shader(gl, gl.VERTEX_SHADER, VERT)
      fs = shader(gl, gl.FRAGMENT_SHADER, visual === 'nucleo'
        ? fragDoNucleo(astroDe(astro).id) : fragDoAstro(astroDe(astro).id, linhas))
      prog = gl.createProgram()
      gl.attachShader(prog, vs)
      gl.attachShader(prog, fs)
      gl.bindAttribLocation(prog, 0, 'p') // posição fixa: consultar o atributo antes do link pronto bloquearia
      // compilação paralela: sem a extensão, a primeira leitura de status bloquearia a página por segundos
      // (extensões também se perdem com o contexto: pedir de novo a cada criação)
      parallel = gl.getExtension('KHR_parallel_shader_compile')
      gl.linkProgram(prog)
      buf = gl.createBuffer()
      gl.bindBuffer(gl.ARRAY_BUFFER, buf)
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
      gl.enableVertexAttribArray(0)
      gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0)
      tex = noiseTexture(gl)
      gl.viewport(0, 0, canvas.width, canvas.height)
      U = null
      ready = false
      failed = false
    }
    const deleteResources = () => {
      gl.deleteBuffer(buf)
      gl.deleteTexture(tex)
      gl.deleteProgram(prog)
      gl.deleteShader(vs)
      gl.deleteShader(fs)
    }
    createResources()
    const finishLink = () => {
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
        console.error('CosmosScene: shader', gl.getShaderInfoLog(fs) || gl.getProgramInfoLog(prog))
        failed = true
        return
      }
      gl.useProgram(prog)
      U = Object.fromEntries([...names, 'uOct', 'uLayers', 'uNoise'].map(n => [n, gl.getUniformLocation(prog, n)]))
      gl.uniform1i(U.uOct, 5)
      gl.uniform1i(U.uLayers, 4)
      gl.activeTexture(gl.TEXTURE0)
      gl.bindTexture(gl.TEXTURE_2D, tex)
      gl.uniform1i(U.uNoise, 0)
      ready = true
      canvas.classList.remove('cosmos-fallback')
    }

    const dprCap = Math.min(window.devicePixelRatio || 1, 1.5)
    let scale = 0.75
    const resize = () => {
      const w = Math.max(1, Math.round(window.innerWidth * dprCap * scale))
      const h = Math.max(1, Math.round(window.innerHeight * dprCap * scale))
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w
        canvas.height = h
        gl.viewport(0, 0, w, h)
      }
    }
    resize()
    window.addEventListener('resize', resize)

    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const tierOf = tg => TIERS[tg.alert ? 'alerta' : tg.tier] || TIERS.regras
    const t0 = tierOf(target.current)
    const cur = {
      listen: 0, think: 0, speak: 0, wait: 0, energy: 0, alert: 0, boot: 0,
      temp: t0.temp, giant: t0.giant, tint: hexToRgb(t0.galaxy),
      expand: 0, spin: 0, clock: 0,
    }
    // SPIKE: o sol anda entre repouso e modo palco por interpolação no tempo (mesma curva e duração do CSS dos painéis)
    const sol = { ...target.current.sun, de: null, para: target.current.sun, t0: 0 }
    const moverSol = now => {
      const alvo = target.current.sun
      if (alvo !== sol.para) Object.assign(sol, { de: { x: sol.x, y: sol.y, r: sol.r }, para: alvo, t0: now })
      if (!sol.de) return false
      const p = Math.min(1, (now - sol.t0) / TRANSICAO_MS)
      const e = easeInOutCubic(p)
      sol.x = lerp(sol.de.x, sol.para.x, e)
      sol.y = lerp(sol.de.y, sol.para.y, e)
      sol.r = lerp(sol.de.r, sol.para.r, e)
      if (p >= 1) sol.de = null
      return p < 1
    }

    let raf = 0
    let last = performance.now()
    let marca = last // cadência do limite de quadros (pacing.js)
    let acc = 0
    let frames = 0

    const draw = () => {
      const aspect = canvas.width / canvas.height
      const mobile = aspect < 0.85
      gl.uniform2f(U.uRes, canvas.width, canvas.height)
      gl.uniform1f(U.uTime, cur.clock)
      gl.uniform1f(U.uExpand, cur.expand)
      gl.uniform1f(U.uSpin, cur.spin)
      gl.uniform1f(U.uListen, cur.listen)
      gl.uniform1f(U.uThink, cur.think)
      gl.uniform1f(U.uSpeak, cur.speak)
      gl.uniform1f(U.uEnergy, cur.energy)
      gl.uniform1f(U.uAlert, cur.alert)
      gl.uniform1f(U.uBoot, cur.boot)
      gl.uniform1f(U.uTemp, cur.temp)
      gl.uniform1f(U.uGiant, cur.giant)
      gl.uniform3fv(U.uTint, cur.tint)
      const r = mobile ? (visual === 'nucleo' ? 0.1 : 0.085) : sol.r
      gl.uniform2f(U.uSun, mobile ? 0 : sol.x, mobile ? 0.17 : sol.y)
      gl.uniform1f(U.uSunR, r)
      gl.uniform1f(U.uFlameLim, flameLim(r))
      // onda de voz: aparece falando e pulsa com a energia de cada trecho
      gl.uniform1f(U.uWave, cur.speak * (0.25 + 0.75 * cur.energy))
      gl.drawArrays(gl.TRIANGLES, 0, 3)
    }

    const frame = now => {
      if (document.hidden || lost) { // segurança: um callback já agendado não reagenda oculto ou sem contexto
        raf = 0
        return
      }
      if (!ready) {
        if (failed) {
          raf = 0
          return
        }
        if (!parallel || gl.getProgramParameter(prog, parallel.COMPLETION_STATUS_KHR)) finishLink()
        last = marca = now
        raf = requestAnimationFrame(frame)
        return
      }
      // limite de quadros: 30 fps em repouso e escutando, 60 fps pensando, falando ou com o sol em movimento
      const fps = moverSol(now) ? 60 : fpsAlvo(target.current.state)
      const prox = proximoQuadro(now, marca, fps)
      if (prox === null) {
        raf = requestAnimationFrame(frame)
        return
      }
      marca = prox
      const realDt = (now - last) / 1000
      const dt = Math.min(0.05, realDt) * (reduce ? 0.3 : 1)
      last = now

      // qualidade adaptativa: mede ~1 s de quadros e ajusta a resolução interna
      acc += realDt
      frames += 1
      if (acc > 1) {
        const ms = (acc / frames) * 1000
        // limiares folgados: navegadores que limitam a 30 fps (aba em 2º plano, economia) não derrubam a resolução;
        // a subida compara com o alvo do limite, senão a 30 fps a resolução nunca voltaria a 1
        if (ms > 45 && scale > 0.5) scale = Math.max(0.5, scale - 0.1)
        else if (ms < (1000 / fps) * 1.2 && scale < 1) scale = Math.min(1, scale + 0.05)
        resize()
        if (statsRef) statsRef.current = { fps: Math.round(frames / acc), scale }
        acc = 0
        frames = 0
      }

      const tg = target.current
      const k = 1 - Math.exp(-dt * 3.5)
      cur.listen = lerp(cur.listen, tg.state === 'listening' ? 1 : 0, k)
      cur.think = lerp(cur.think, tg.state === 'thinking' ? 1 : 0, k)
      cur.speak = lerp(cur.speak, tg.state === 'speaking' ? 1 : 0, k)
      cur.wait = lerp(cur.wait, tg.state === 'waiting' ? 1 : 0, k)
      cur.alert = lerp(cur.alert, tg.alert ? 1 : 0, k)
      cur.boot = Math.min(1, cur.boot + dt / 3.2)
      if (energyRef) {
        cur.energy = Math.max(cur.energy * Math.exp(-dt * 3), energyRef.current || 0, cur.wait * pulsoDaEspera(cur.clock))
        energyRef.current = (energyRef.current || 0) * Math.exp(-dt * 6)
      }
      const t = tierOf(tg)
      // temperatura interpola em escala log (o olho percebe a cor assim)
      cur.temp = Math.exp(lerp(Math.log(cur.temp), Math.log(t.temp), k * 0.8))
      cur.giant = lerp(cur.giant, t.giant, k * 0.8)
      const tint = hexToRgb(t.galaxy)
      cur.tint = cur.tint.map((v, i) => lerp(v, tint[i], k * 0.8))

      cur.clock += dt
      cur.expand += dt * (1 + 2.2 * cur.think + 0.8 * cur.speak - 0.5 * cur.listen - 0.6 * cur.wait)
      cur.spin += dt * (0.025 + 0.09 * cur.think - 0.01 * cur.listen - 0.015 * cur.wait)

      draw()
      raf = requestAnimationFrame(frame)
    }
    const start = () => {
      if (raf || document.hidden || lost) return
      // retoma do instante atual: sem salto de tempo e sem rajada de quadros acumulados
      last = marca = performance.now()
      acc = 0
      frames = 0
      raf = requestAnimationFrame(frame)
    }
    // aba oculta: a animação para de vez (sem rAF nenhum) e volta ao ficar visível
    const onVisibility = () => {
      if (!document.hidden) return start()
      cancelAnimationFrame(raf)
      raf = 0
    }
    document.addEventListener('visibilitychange', onVisibility)
    // perda de contexto (driver reiniciado, GPU disputada): nada é desenhado até o navegador devolver o contexto;
    // na volta, shaders, programa, buffer, textura e uniforms são recriados e a animação segue do estado atual
    const onLost = e => {
      e.preventDefault() // sem isso o navegador não restaura o contexto
      lost = true
      cancelAnimationFrame(raf)
      raf = 0
      canvas.classList.add('cosmos-fallback')
    }
    const onRestored = () => {
      lost = false
      createResources()
      start()
    }
    canvas.addEventListener('webglcontextlost', onLost)
    canvas.addEventListener('webglcontextrestored', onRestored)
    start()

    if (statsRef) {
      window.__cosmosStill = ({ t = 8, energy = 0.8 } = {}) => {
        if (lost) return false
        if (!ready) finishLink()
        if (!ready) return false
        const tg = target.current
        const tier = tierOf(tg)
        Object.assign(cur, {
          listen: tg.state === 'listening' ? 1 : 0, think: tg.state === 'thinking' ? 1 : 0,
          speak: tg.state === 'speaking' ? 1 : 0, wait: tg.state === 'waiting' ? 1 : 0, alert: tg.alert ? 1 : 0, boot: 1,
          energy: tg.state === 'speaking' ? energy : 0, temp: tier.temp, giant: tier.giant,
          tint: hexToRgb(tier.galaxy), clock: t, expand: t * 1.5, spin: t * 0.05,
        })
        draw()
        return true
      }
    }

    return () => {
      cancelAnimationFrame(raf)
      document.removeEventListener('visibilitychange', onVisibility)
      if (statsRef) delete window.__cosmosStill
      window.removeEventListener('resize', resize)
      canvas.removeEventListener('webglcontextlost', onLost)
      canvas.removeEventListener('webglcontextrestored', onRestored)
      deleteResources()
    }
  }, [energyRef, statsRef, astro, linhas, visual])

  return <canvas ref={canvasRef} className="cosmos" aria-hidden="true" />
}
