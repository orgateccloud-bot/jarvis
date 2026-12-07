"""Laço da escuta: quadro a quadro, VAD → recorte da fala → Whisper → comando (Decisão B).

Ativação pelo Whisper (decisão de 31/10, depois das gravações do usuário): o modelo pronto "hey jarvis" só pegou
8 de 28 falas com "Jarvis" na voz dele; o Whisper, com a dica "Jarvis", ouviu o vocativo em 23 de 28. Então toda
fala é transcrita e só vale se o vocativo abrir uma frase (comando.classificar). Até 31/10 as falas com mais de 8 s
só iam ao Whisper se o modelo pronto disparasse, e com conversa ao redor o pedido emendado nelas se perdia sem deixar
rastro; hoje o modelo pronto só marca `atalho` no Evento.

Fase 2b: devolve o Evento e o chamador só registra no log. Na 2c o Evento vira pergunta à API e resposta falada.
"""

from __future__ import annotations

import math
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

from jarvis.voz.ativacao import Ativacao
from jarvis.voz.comando import FALA_CURTA_S, Comando, classificar
from jarvis.voz.config import QUADRO
from jarvis.voz.fala_fim import SEG_QUADRO, SILENCIO_MS, FimDeFala
from jarvis.voz.transcricao import Transcricao, Transcritor

PREROLL = 6           # quadros antes da 1ª voz (480 ms): o VAD demora um pouco a subir no começo da fala
MIN_FALA_S = 0.3      # mais curto que isso é estalo, tosse ou batida: nem vai ao Whisper
# Transcrição adiantada: com este silêncio o Whisper já começa, em paralelo com a espera do fim da fala; se a
# pessoa voltar a falar, o resultado é descartado. Na voz do usuário (31/10) o Whisper levava ~0,55 s e a espera
# 0,72 s, em sequência (~1,27 s); adiantado, o Whisper fica escondido dentro da espera.
ESPECULAR_QUADROS = 3  # 240 ms
FUNDO_QUADROS = 125    # 10 s de quadros sem voz para estimar o ruído de fundo


def rms(quadro: np.ndarray) -> float:
    q = quadro.astype(np.float32)
    return float(np.sqrt(np.mean(q * q))) if len(q) else 0.0


def nivel_db(valor: float) -> float:
    """RMS de amostras int16 em dBFS (0 = escala cheia)."""
    return 20 * math.log10(max(valor, 1.0) / 32768)


@dataclass(frozen=True)
class Evento:
    comando: Comando
    transcricao: Transcricao
    duracao_fala_s: float
    espera_fim_s: float   # silêncio esperado para decidir que a fala acabou
    latencia_s: float     # do último quadro com voz até a transcrição pronta (espera + o que faltou do Whisper)
    atalho: bool          # o modelo pronto "hey jarvis" também disparou nesta fala
    adiantada: bool = False  # a transcrição começou durante o silêncio e foi aproveitada
    volume_db: float = math.nan  # volume da fala em dBFS: só o número, para calibrar um filtro de proximidade
    fundo_db: float = math.nan   # ruído de fundo nos ~10 s antes da fala, em dBFS


@dataclass
class Contagem:
    falas: int = 0          # trechos de voz recortados pelo VAD
    curtas_demais: int = 0
    longas: int = 0         # transcritas com mais de FALA_CURTA_S (conversa ao redor emendada)
    transcritas: int = 0
    adiantadas: int = 0     # transcrições que começaram no silêncio e foram aproveitadas
    descartadas: int = 0    # adiantadas jogadas fora porque a pessoa voltou a falar
    comandos: dict = field(default_factory=dict)  # tipo do comando → quantas


class Escuta:
    def __init__(self, ativacao: Ativacao, transcritor: Transcritor, silencio_ms: int = SILENCIO_MS):
        self.ativacao = ativacao
        self.transcritor = transcritor
        self.fim = FimDeFala(ativacao.vad, silencio_ms=silencio_ms)
        self._preroll: deque[tuple[np.ndarray, float]] = deque(maxlen=PREROLL)
        self._fundo: deque[float] = deque(maxlen=FUNDO_QUADROS)  # RMS dos últimos quadros sem voz
        self.gravando = False
        self._atalho = False
        self.contagem = Contagem()
        # um Whisper por vez: a transcrição adiantada e a final passam pela mesma fila
        self._fila = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper")
        self._adiantada: tuple[Future, int | None] | None = None  # (resultado, último quadro com voz naquele ponto)

    def processar(self, quadro: np.ndarray) -> Evento | None:
        s = self.ativacao.score(quadro)   # modelo pronto: só marca `atalho` no Evento
        p = self.ativacao.vad(quadro)     # um VAD por quadro, compartilhado com o recorte da fala
        if not self.gravando:
            self._preroll.append((quadro, p))
            if p >= self.fim.limiar:      # começou uma fala
                quadros, probs = zip(*self._preroll, strict=True)
                self.fim.iniciar(list(quadros), list(probs))
                self.gravando, self._atalho = True, self.ativacao.confirma(s)
            else:
                self._fundo.append(rms(quadro))
            return None
        self._atalho = self._atalho or self.ativacao.confirma(s)
        if self.fim.adicionar(quadro, p):
            return self._encerrar()
        if self._adiantada and self._adiantada[1] != self.fim.ultima_voz:
            self._adiantada = None            # voltou a falar: o texto adiantado ficou incompleto
            self.contagem.descartadas += 1
        if self._adiantada is None and self.fim.silencio == ESPECULAR_QUADROS and self._vale_transcrever():
            self._adiantada = (self._fila.submit(self.transcritor.transcrever, self.fim.audio), self.fim.ultima_voz)
        return None

    def _vale_transcrever(self) -> bool:
        return self.fim.duracao_fala_s >= MIN_FALA_S

    def descartar(self) -> None:
        """Joga fora a fala em andamento: o microfone vai ficar mudo (half-duplex) e o JARVIS vai falar."""
        self.gravando, self._atalho, self._adiantada = False, False, None
        self._preroll.clear()
        self.ativacao.reset()

    def encerrar(self) -> Evento | None:
        """Fecha uma fala em andamento (fim do áudio de teste ou desligamento)."""
        return self._encerrar() if self.gravando else None

    def _encerrar(self) -> Evento | None:
        c = self.contagem
        c.falas += 1
        duracao, atalho = self.fim.duracao_fala_s, self._atalho
        espera = self.fim.quadros_desde_a_voz * SEG_QUADRO
        audio = self.fim.audio
        adiantada = self._adiantada if self._adiantada and self._adiantada[1] == self.fim.ultima_voz else None
        self.gravando, self._atalho, self._adiantada = False, False, None
        self._preroll.clear()
        self.ativacao.reset()  # zera também o VAD: a próxima fala começa do zero
        if duracao < MIN_FALA_S:
            c.curtas_demais += 1
            return None
        c.longas += duracao > FALA_CURTA_S
        t0 = time.monotonic()
        futuro = adiantada[0] if adiantada else self._fila.submit(self.transcritor.transcrever, audio)
        tr = futuro.result()
        faltou = time.monotonic() - t0  # o que ainda faltava do Whisper quando o fim da fala foi confirmado
        cmd = classificar(tr.texto, duracao, tr.no_speech_prob)
        c.transcritas += 1
        c.adiantadas += bool(adiantada)
        c.comandos[cmd.tipo] = c.comandos.get(cmd.tipo, 0) + 1
        volume, fundo = self._niveis()
        return Evento(cmd, tr, duracao, espera, espera + faltou, atalho, adiantada=bool(adiantada),
                      volume_db=volume, fundo_db=fundo)

    def _niveis(self) -> tuple[float, float]:
        """Volume da fala (quadro forte: percentil 90, para as pausas não puxarem para baixo) e ruído de fundo."""
        voz = self.fim.quadros[self.fim.primeira_voz:self.fim.ultima_voz + 1]
        volume = nivel_db(float(np.percentile([rms(q) for q in voz], 90)))
        return volume, nivel_db(float(np.median(self._fundo))) if self._fundo else math.nan

    def processar_clip(self, audio: np.ndarray) -> list[Evento]:
        """Simula a escuta contínua num áudio inteiro (testes e medição). Inclui os eventos "nada"."""
        self.ativacao.reset()
        self.gravando = False
        self._preroll.clear()
        eventos = []
        for i in range(len(audio) // QUADRO):
            if ev := self.processar(audio[i * QUADRO:(i + 1) * QUADRO]):
                eventos.append(ev)
        if ev := self.encerrar():
            eventos.append(ev)
        return eventos
