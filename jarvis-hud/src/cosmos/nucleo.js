// Visual "núcleo" do HUD: anel luminoso, núcleo de partículas e linhas de luz em órbita, sobre fundo quase preto.
// Inspirado no MIRA-HUD (github.com/RubenM1990/MIRA-HUD); o shader é próprio, sem código de lá.
// Usa os mesmos uniforms do cosmos (shaders.js). `uSun` e `uSunR` são o centro e o raio do anel.

/** Raio e altura do anel (fração da altura da tela): sozinho na tela e recolhido durante a conversa. */
export const ANEL = { x: 0, y: 0.09, r: 0.175 }
export const ANEL_CONVERSA = { x: 0, y: 0.21, r: 0.105 }

// cor de destaque de cada JARVIS, pelo id de lib/astro.js: o que antes o astro dizia, agora o anel diz
const DESTAQUE = {
  0: [1.0, 0.68, 0.3], // Sol: ouro
  1: [1.0, 0.42, 0.24], // Marte: ferrugem
  2: [0.95, 0.78, 0.45], // Saturno: areia
  3: [0.25, 0.85, 1.0], // Netuno: ciano
  4: [1.0, 0.84, 0.6], // Vênus: creme
}

export const fragDoNucleo = (id = 0) => {
  const cor = (DESTAQUE[id] || DESTAQUE[0]).map(v => v.toFixed(3)).join(', ')
  return `#version 300 es\n#define DESTAQUE vec3(${cor})\n${CORPO}`
}

const CORPO = `
precision highp float;
out vec4 o;

uniform vec2  uRes;
uniform float uTime, uExpand, uSpin;
uniform float uListen, uThink, uSpeak, uEnergy, uAlert, uBoot;
uniform vec3  uTint;      // cor da camada que respondeu
uniform vec2  uSun;
uniform float uSunR;
uniform int   uOct, uLayers;
uniform sampler2D uNoise;

const vec3 AZUL = vec3(0.12, 0.36, 1.0);
const vec3 CIANO = vec3(0.16, 0.66, 1.0);
const vec3 BRANCO = vec3(0.86, 0.94, 1.0);
const int N_LINHAS = 9;

float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p){
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return texture(uNoise, (i + f + 0.5) / 256.0).r;
}
float fbm(vec2 p, int oct){
  float v = 0.0, a = 0.5; mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
  for (int i = 0; i < oct; i++){ v += a * noise(p); p = m * p; a *= 0.5; }
  return v;
}
mat2 rot(float a){ float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
vec3 aces(vec3 x){ return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }

// estrelas esparsas que se aproximam devagar
vec3 estrelas(vec2 uv){
  vec3 c = vec3(0.0);
  for (int i = 0; i < uLayers - 1; i++){
    float fi = float(i);
    float fase = uExpand * 0.03 + fi / float(uLayers - 1);
    float z = fract(fase);
    float dens = mix(22.0, 5.0, z);
    vec2 p = uv * dens + vec2(fi * 31.7 + floor(fase) * 7.3, fi * 17.1);
    vec2 id = floor(p);
    float h = hash(id);
    if (h < 0.84) continue;
    vec2 f = fract(p) - 0.5 - (vec2(hash(id + 3.1), hash(id + 8.7)) - 0.5) * 0.6;
    float d = length(f) / dens;
    float pisca = 0.55 + 0.45 * sin(uTime * (0.6 + h * 2.0) + h * 50.0);
    c += BRANCO * smoothstep(0.0022, 0.0, d) * pisca * sin(z * 3.14159) * 0.55;
  }
  return c;
}

// névoa em cristas finas, só em volta do anel
vec3 nevoa(vec2 sv, float sr){
  float faixa = smoothstep(0.92, 1.15, sr) * smoothstep(3.3, 1.2, sr);
  if (faixa < 0.002) return vec3(0.0);
  vec2 p = sv * 0.85;
  vec2 q = vec2(fbm(p + uTime * 0.03, uOct - 2), fbm(p * 1.1 - uTime * 0.025 + 5.0, uOct - 2));
  float a = fbm(p * 1.3 + q * 1.9, uOct);
  float crista = pow(1.0 - abs(a * 2.0 - 1.0), 7.0);
  float corpo = smoothstep(0.42, 0.75, a);
  float vivo = 0.55 + 0.3 * uThink + 0.25 * uListen + 0.55 * uEnergy;
  vec3 cor = mix(AZUL * 0.55, mix(CIANO, uTint, 0.4), crista);
  return cor * (corpo * 0.2 + crista * 0.34) * faixa * vivo;
}

// linhas em órbita: curvas fechadas calculadas sem atan, com trechos grossos e quentes que percorrem cada uma
vec3 linhas(vec2 sv, float sr, float R){
  if (sr < 0.8 || sr > 2.6) return vec3(0.0);
  float px = 1.0 / uRes.y;
  float forca = 0.62 + 0.2 * uListen + 0.35 * uThink + 0.2 * uSpeak + 0.6 * uEnergy;
  float amp = 0.15 + 0.1 * uEnergy + 0.04 * uThink;
  vec3 c = vec3(0.0);
  for (int i = 0; i < N_LINHAS; i++){
    float fi = float(i);
    float s = mod(fi, 2.0) < 0.5 ? 1.0 : -1.0;
    float achat = 0.8 + 0.18 * fract(fi * 0.618);
    vec2 q = rot(fi * 1.27 + s * (uTime * 0.05 + uSpin * 0.6)) * sv;
    vec2 v = vec2(q.x, q.y / achat);
    float r = max(length(v), 1e-3);
    vec2 e = v / r;
    vec2 e2 = vec2(e.x * e.x - e.y * e.y, 2.0 * e.x * e.y);
    vec2 e3 = vec2(e2.x * e.x - e2.y * e.y, e2.y * e.x + e2.x * e.y);
    float f1 = uTime * 0.13 * s + fi * 4.3, f2 = uTime * 0.19 + fi * 2.1, f3 = uTime * -0.15 + fi * 3.7;
    vec2 p1 = vec2(cos(f1), sin(f1)), p2 = vec2(cos(f2), sin(f2)), p3 = vec2(cos(f3), sin(f3));
    float alvo = 1.2 + 0.085 * fi + amp * (0.9 * dot(e, p1) + 0.8 * dot(e2, p2) + 0.55 * dot(e3, p3));
    float da = amp * (0.9 * (e.x * p1.y - e.y * p1.x) + 1.6 * (e2.x * p2.y - e2.y * p2.x)
             + 1.65 * (e3.x * p3.y - e3.y * p3.x));
    vec2 grad = e - vec2(-e.y, e.x) * da / r;
    grad.y /= achat;
    float d = abs(r - alvo) / max(length(grad), 0.3) * R;
    float fase = uTime * 0.34 * s + fi * 1.9;
    float luz = pow(0.5 + 0.5 * dot(e, vec2(cos(fase), sin(fase))), 3.0);       // trecho aceso
    float larg = max(px * 0.8, 0.0009 + 0.0020 * luz);
    vec3 cor = mix(AZUL, CIANO, fract(fi * 0.37));
    if (i == 3 || i == 7) cor = DESTAQUE;                                        // a cor deste JARVIS
    else if (i == 5) cor = uTint;                                                // a camada em uso
    float fio = exp(-d * d / (larg * larg));
    float halo = exp(-d * 85.0) * 0.28 + exp(-d * 24.0) * 0.05;
    c += (mix(cor, BRANCO, 0.75 * luz * fio) * fio * 1.25 + cor * halo) * (0.16 + 1.1 * luz);
  }
  return c * forca * smoothstep(0.88, 1.06, sr);
}

// miolo: nuvem de partículas que gira, com centro quente
vec3 particulas(vec2 sv, float sr){
  if (sr > 1.0) return vec3(0.0);
  float fervor = 0.5 * uThink + 0.7 * uEnergy + 0.25 * uListen;
  vec3 c = mix(vec3(0.010, 0.022, 0.065), vec3(0.03, 0.08, 0.26), exp(-sr * sr * 4.5));
  float raio = 0.50 + 0.10 * uEnergy + 0.05 * uThink + 0.02 * sin(uTime * 0.9);
  for (int i = 0; i < uLayers; i++){
    float fi = float(i);
    vec2 p = rot((uTime * 0.05 + uSpin * 1.6) * (1.0 + fi * 0.45) * (mod(fi, 2.0) < 0.5 ? 1.0 : -0.7) + fi) * sv
           * (15.0 + fi * 6.0);
    vec2 id = floor(p);
    float h = hash(id + fi * 19.0);
    vec2 f = fract(p) - 0.5 - (vec2(hash(id + 3.1 + fi), hash(id + 8.7 + fi)) - 0.5) * 0.7;
    float presente = step(h, 0.95 * exp(-pow(length(id + 0.5) / (15.0 + fi * 6.0) / raio, 2.0) * 1.6));
    float d = length(f);
    float brilho = 0.5 + 0.5 * sin(uTime * (1.0 + 3.0 * h) + h * 60.0);
    c += mix(CIANO, BRANCO, h) * presente * (smoothstep(0.15, 0.02, d) + exp(-d * 9.0) * 0.3) * (0.4 + 0.8 * brilho);
  }
  float cor = exp(-sr * sr * 60.0);
  c += mix(CIANO, BRANCO, 0.7) * (cor * 1.5 + exp(-sr * 7.0) * 0.6) * (0.75 + 0.9 * fervor);
  // arcos finos de instrumento
  float arco = exp(-pow((sr - 0.86) * 130.0, 2.0)) * smoothstep(0.15, 0.5, sin(atan(sv.y, sv.x) * 2.0 + uTime * 0.25));
  return c + AZUL * arco * 0.5;
}

// equalizador radial junto ao anel: aparece ouvindo e falando
vec3 equalizador(vec2 sv, float sr){
  float vivo = max(uSpeak, uListen * 0.5);
  if (vivo < 0.01 || sr < 0.74 || sr > 0.96) return vec3(0.0);
  float a = atan(sv.y, sv.x) / 6.2831853 * 96.0;
  float k = floor(a);
  float nivel = noise(vec2(k * 0.63, uTime * 5.0)) * (0.25 + 0.95 * uEnergy);
  float barra = smoothstep(0.34, 0.2, abs(fract(a) - 0.5)) * smoothstep(0.0, 0.01, sr - (0.94 - 0.18 * nivel))
              * smoothstep(0.95, 0.94, sr);
  return mix(CIANO, BRANCO, 0.35) * barra * vivo * 0.85;
}

void main(){
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes) / uRes.y;
  vec2 g = uv - uSun;
  float nasce = smoothstep(0.1, 0.8, uBoot);
  float R = max(uSunR * (0.55 + 0.45 * nasce) * (1.0 + 0.018 * uEnergy), 1e-4);
  vec2 sv = g / R;
  float sr = length(sv);

  vec3 col = mix(vec3(0.010, 0.018, 0.048), vec3(0.003, 0.005, 0.014), smoothstep(0.1, 1.0, length(g)));
  float fora = smoothstep(0.985, 1.0, sr);
  col += estrelas(uv) * fora;
  // duas ondas longas que cruzam a tela por trás do anel
  for (int i = 0; i < 2; i++){
    float fi = float(i);
    float y = (fi * 2.0 - 1.0) * 0.05 + 0.10 * sin(g.x * (2.3 + fi) + uTime * 0.22 + fi * 2.0)
            + 0.03 * sin(g.x * 6.1 - uTime * 0.3);
    float d = abs(g.y - y * smoothstep(0.1, 0.7, abs(g.x)));
    col += AZUL * (exp(-d * d * 400000.0) * 0.28 + exp(-d * 90.0) * 0.035) * smoothstep(0.2, 0.4, abs(g.x)) * smoothstep(0.62, 0.42, abs(g.x)) * fora;
  }
  col += nevoa(sv, sr) * nasce;
  col = mix(particulas(sv, sr) * nasce, col, fora);
  col += equalizador(sv, sr) * nasce;
  col += linhas(sv, sr, R) * nasce;

  // anel: fio branco, borda na cor do JARVIS e derrame azul
  float d = abs(sr - 1.0) * R;
  float px = 1.0 / uRes.y;
  float w = max(px, 0.0016);
  float clarao = 1.0 + 0.9 * uEnergy + 0.25 * uListen;
  vec3 borda = mix(DESTAQUE, vec3(1.0, 0.2, 0.12), uAlert);
  col += (mix(borda, BRANCO, 0.55) * exp(-d * d / (w * w)) * 1.9 + borda * exp(-d * 150.0) * 0.8
       + mix(AZUL, uTint, 0.35) * exp(-d * 26.0) * (sr > 1.0 ? 0.34 : 0.16)) * clarao * nasce;
  // alerta: onda vermelha que sai do anel
  float cz = fract(uTime * 0.4);
  col += vec3(1.0, 0.22, 0.12) * exp(-abs(sr - 1.0 - cz * 1.6) * 14.0) * (1.0 - cz) * uAlert * 0.9;

  col = aces(col * 1.1);
  vec2 vq = gl_FragCoord.xy / uRes - 0.5;
  col *= 1.0 - 0.5 * dot(vq, vq);
  col += (hash(gl_FragCoord.xy + fract(uTime) * 91.0) - 0.5) * 0.014;
  o = vec4(col, 1.0);
}`
