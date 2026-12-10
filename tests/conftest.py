"""Fakes do SDK da Anthropic: nenhum teste chama a API real nem gasta dinheiro."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from jarvis.config import Settings


class _Block(SimpleNamespace):
    def to_dict(self):
        return dict(self.__dict__)


def _delta_event(kind: str, value: str):
    attr = "thinking" if kind == "thinking_delta" else "text"
    return SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type=kind, **{attr: value}))


def text_turn(text: str, stop_reason: str = "end_turn") -> dict:
    return {"content": [{"type": "text", "text": text}], "stop_reason": stop_reason}


def tool_turn(name: str, tool_input: dict, tool_id: str = "toolu_1", text: str = "") -> dict:
    content = [{"type": "text", "text": text}] if text else []
    content.append({"type": "tool_use", "id": tool_id, "name": name, "input": tool_input})
    return {"content": content, "stop_reason": "tool_use"}


class FakeStream:
    def __init__(self, owner, kwargs, turn):
        self.owner = owner
        self.kwargs = kwargs
        self.turn = turn

    async def __aenter__(self):
        if self.owner.raise_exc:
            raise self.owner.raise_exc
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        async def gen():
            yield _delta_event("thinking_delta", "pensando...")
            for b in self.turn["content"]:
                if b["type"] == "text" and b["text"]:
                    yield _delta_event("text_delta", b["text"])
                elif b["type"] == "server_tool_use":
                    yield SimpleNamespace(type="content_block_start", content_block=_Block(**b))

        return gen()

    async def get_final_message(self):
        blocks = [_Block(type="thinking", thinking="pensando...", signature="sig")]
        blocks += [_Block(**b) for b in self.turn["content"]]
        return SimpleNamespace(
            content=blocks,
            stop_reason=self.turn["stop_reason"],
            model=self.kwargs["model"],
            usage=SimpleNamespace(
                input_tokens=800, output_tokens=300, cache_read_input_tokens=6000, cache_creation_input_tokens=0,
                iterations=self.turn.get("iterations"),
            ),
        )


class FakeFiles:
    """Files API falsa: store[file_id] = (nome, bytes). Id ausente levanta OSError (falha de download)."""

    def __init__(self):
        self.store: dict[str, tuple[str, bytes]] = {}

    async def retrieve_metadata(self, file_id):
        if file_id not in self.store:
            raise OSError(f"arquivo {file_id} indisponível")
        nome, dados = self.store[file_id]
        return SimpleNamespace(id=file_id, filename=nome, size_bytes=len(dados))

    async def download(self, file_id):
        async def read():
            return self.store[file_id][1]

        return SimpleNamespace(read=read)


def sandbox_file_turn(file_ids, text="Pronto.", extra=None) -> dict:
    """Resposta em que um comando bash do sandbox deixou arquivos em $OUTPUT_DIR."""
    content = [
        {"type": "server_tool_use", "id": "srvtoolu_1", "name": "bash_code_execution",
         "input": {"command": 'cp /tmp/r.csv "$OUTPUT_DIR/"'}},
        {"type": "bash_code_execution_tool_result", "tool_use_id": "srvtoolu_1",
         "content": {"type": "bash_code_execution_result", "stdout": "r.csv\n", "stderr": "", "return_code": 0,
                     "content": [{"type": "bash_code_execution_output", "file_id": f} for f in file_ids]}},
        {"type": "text", "text": text},
    ]
    if extra:
        content.append(extra)
    return {"content": content, "stop_reason": "tool_use" if extra else "end_turn"}


class FakeAnthropic:
    """reply_pieces/stop_reason: resposta simples. script: lista de turnos (text_turn/tool_turn) em sequência;
    o último se repete. stop_reason também aceita lista (um por chamada)."""

    def __init__(self, reply_pieces=("Às ", "ordens."), stop_reason="end_turn", raise_exc=None, script=None):
        if script is None:
            reasons = [stop_reason] if isinstance(stop_reason, str) else list(stop_reason)
            script = [text_turn("".join(reply_pieces), r) for r in reasons]
        self.script = script
        self.raise_exc = raise_exc
        self.calls: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))
        self.files = FakeFiles()

    def _stream(self, **kwargs):
        # cópia rasa da lista: o histórico real cresce depois da chamada
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        turn = self.script[min(len(self.calls), len(self.script)) - 1]
        return FakeStream(self, kwargs, turn)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_TOKEN", "token-de-teste")
    monkeypatch.setenv("JARVIS_PASTAS", str(tmp_path / "pasta_permitida"))
    monkeypatch.setenv("JARVIS_ARQUIVO", str(tmp_path / "arquivo"))
    monkeypatch.setenv("JARVIS_CONHECIMENTO", str(tmp_path / "conhecimento"))
    monkeypatch.delenv("JARVIS_AGENTE_TRIBUTARIO_API_KEY", raising=False)   # a chave real do .env não entra
    (tmp_path / "pasta_permitida").mkdir()
    (tmp_path / "arquivo").mkdir()
    s = Settings(data_dir=tmp_path / "dados", monthly_budget_usd=15.0, pii_salt="salt-teste")
    s.data_dir.mkdir(parents=True)
    return s


@pytest.fixture
def perfil_tributario(monkeypatch):
    """Módulos do perfil tributario (agentes e painel fiscal), que vêm desligados no principal. Os testes desses
    módulos usam: pytestmark = pytest.mark.usefixtures("perfil_tributario"), que roda antes do fixture settings."""
    monkeypatch.setenv("JARVIS_AGENTES", "tributario")
    monkeypatch.setenv("JARVIS_PAINEL", "1")


@pytest.fixture
def fake_claude():
    return FakeAnthropic()
