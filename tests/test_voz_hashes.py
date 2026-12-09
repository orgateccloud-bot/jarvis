"""Modelos de voz: o hash esperado fica fixo no código; manifesto adulterado ou download diferente não passam.
Não precisa dos modelos nem do extra [voz]."""

import json
import re
from types import SimpleNamespace

import pytest

from jarvis.voz import baixar as bx
from jarvis.voz.config import (
    ARQUIVOS_WHISPER,
    HASHES_MODELOS,
    MODELOS_ATIVACAO,
    MODELOS_WHISPER,
    REVISOES_WHISPER,
    Pastas,
)


@pytest.fixture
def p(tmp_path):
    pastas = Pastas(tmp_path)
    pastas.ativacao.mkdir(parents=True)
    return pastas


def test_todo_modelo_tem_hash_e_todo_whisper_tem_revisao_fixa():
    esperadas = {f"openwakeword/{n}" for n in MODELOS_ATIVACAO}
    esperadas |= {f"whisper-{w}/{a}" for w in MODELOS_WHISPER for a in ARQUIVOS_WHISPER}
    assert set(HASHES_MODELOS) == esperadas
    assert all(re.fullmatch(r"[0-9a-f]{64}", h) for h in HASHES_MODELOS.values())
    assert set(REVISOES_WHISPER) == set(MODELOS_WHISPER)
    assert all(re.fullmatch(r"[0-9a-f]{40}", r) for r in REVISOES_WHISPER.values())


def test_arquivo_alterado_e_recusado_mesmo_com_manifesto_atualizado(p):
    arq = p.ativacao / "silero_vad.onnx"
    arq.write_bytes(b"modelo adulterado")
    # quem troca o modelo pode trocar o manifesto junto: não adianta mais
    p.manifesto.write_text(json.dumps({"openwakeword/silero_vad.onnx": {"sha256": bx.sha256(arq)}}), encoding="utf-8")
    assert bx.verificar(p, ["silero_vad.onnx"]) == ["silero_vad.onnx: hash diferente do fixado no código"]


def test_ausente_e_sem_hash_fixado(p):
    (p.ativacao / "outro.onnx").write_bytes(b"x")
    erros = bx.verificar(p, ["silero_vad.onnx", "outro.onnx"])
    assert erros[0].startswith("silero_vad.onnx: ausente")
    assert erros[1] == "outro.onnx: sem hash fixado no código (jarvis/voz/config.py)"


def test_download_com_hash_diferente_e_descartado(p, monkeypatch):
    class Cliente:
        def __init__(self, **_):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def get(self, url):
            return SimpleNamespace(content=b"conteudo trocado no servidor", raise_for_status=lambda: None)

    import httpx

    monkeypatch.setattr(httpx, "Client", Cliente)
    with pytest.raises(bx.HashInesperado):
        bx.baixar(p, saida=lambda *_: None)
    assert not any(p.ativacao.iterdir())  # nem o .parcial nem o nome definitivo ficam no disco
