"""Constantes do áudio e onde ficam os modelos de voz (fora do repositório, em JARVIS_VOZ_DIR)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from jarvis.config import Settings, get_settings

TAXA = 16_000          # Hz, mono, PCM 16 bits: o formato que o openWakeWord e o Whisper esperam
QUADRO = 1_280         # amostras = 80 ms; o openWakeWord pede múltiplos de 80 ms
LIMIAR_ATIVACAO = 0.3  # baixo de propósito: o candidato ainda passa pelo VAD (aqui) e pelo Whisper (fase 2b)
LIMIAR_VAD = 0.5       # o disparo só vale com voz no trecho da palavra (ruído puro chega a 0,45 no modelo)

# Release v0.5.1 do openWakeWord: as mesmas URLs de openwakeword/__init__.py, na versão ONNX (a única no Windows).
_OWW = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
MODELOS_ATIVACAO = {
    "melspectrogram.onnx": _OWW + "melspectrogram.onnx",
    "embedding_model.onnx": _OWW + "embedding_model.onnx",
    "hey_jarvis_v0.1.onnx": _OWW + "hey_jarvis_v0.1.onnx",
    "silero_vad.onnx": _OWW + "silero_vad.onnx",  # VAD Silero (MIT) na versão usada pelo openWakeWord
}
# Whisper já convertido para o CTranslate2 (faster-whisper). tokenizer.json é obrigatório: sem ele a biblioteca
# baixa o tokenizador ao carregar o modelo (faster_whisper/transcribe.py).
MODELOS_WHISPER = {"base": "Systran/faster-whisper-base", "small": "Systran/faster-whisper-small"}
ARQUIVOS_WHISPER = ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]
# Revisão fixa de cada Whisper: o download nunca segue o "mais recente" do Hugging Face.
REVISOES_WHISPER = {
    "base": "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
    "small": "536b0662742c02347bc0e980a01041f333bce120",
}
# SHA-256 esperado de cada arquivo, fixado no código (não no manifesto, que fica ao lado dos modelos). Os model.bin
# batem com o SHA-256 que o Hugging Face publica para a revisão acima (conferido em 06/12/2026); os demais vêm do
# download de 30/10/2026, com o tamanho igual ao publicado. Trocar de modelo exige trocar estes valores num commit.
HASHES_MODELOS = {
    "openwakeword/melspectrogram.onnx": "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    "openwakeword/embedding_model.onnx": "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
    "openwakeword/hey_jarvis_v0.1.onnx": "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb",
    "openwakeword/silero_vad.onnx": "a35ebf52fd3ce5f1469b2a36158dba761bc47b973ea3382b3186ca15b1f5af28",
    "whisper-base/config.json": "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
    "whisper-base/model.bin": "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
    "whisper-base/tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "whisper-base/vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
    "whisper-small/config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
    "whisper-small/model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
    "whisper-small/tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "whisper-small/vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}
# Escolha da fase 2b por medição (python -m jarvis.voz.medir, GTX 1660 SUPER): small na GPU em int8_float16 tem o
# mesmo acerto do float16 e é ~3x mais rápido (0,34 s × 0,92 s por fala). Sem GPU: small na CPU (2,4 s, mais lento,
# mas o base erra "que horas são" e alucina no silêncio).
WHISPER = os.getenv("JARVIS_VOZ_WHISPER", "small")
WHISPER_GPU = ("cuda", os.getenv("JARVIS_VOZ_COMPUTE", "int8_float16"))
WHISPER_CPU = ("cpu", "int8")


@dataclass(frozen=True)
class Pastas:
    raiz: Path

    @property
    def modelos(self) -> Path:
        return self.raiz / "modelos"

    @property
    def ativacao(self) -> Path:
        return self.modelos / "openwakeword"

    def whisper(self, nome: str) -> Path:
        return self.modelos / f"whisper-{nome}"

    @property
    def gravacoes(self) -> Path:
        """Gravações da voz do usuário para medir acerto: nunca entram no git."""
        return self.raiz / "gravacoes"

    @property
    def manifesto(self) -> Path:
        return self.modelos / "manifesto.json"


def pastas(settings: Settings | None = None) -> Pastas:
    return Pastas((settings or get_settings()).voz_dir())
