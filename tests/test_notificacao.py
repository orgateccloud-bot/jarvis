"""O texto do lembrete chega à notificação como ele é: o PowerShell não expande nem executa nada dele."""

import subprocess
import sys

import pytest

winotify = pytest.importorskip("winotify", reason="winotify só existe no Windows")
from jarvis.proactive import notify as modulo

TEXTOS = [
    "$(1+1) e R$500",
    'aspas "retas", “curvas” e crase `n',
    "linha 1\n\"@\nWrite-Output INVADIU\n@\"",
    '"; Write-Output INVADIU; "',
    "fecha ]]> o CDATA",
    "chaves {title} e {0}, 50% & <b>",
    "reunião às 15h — ação nº 1",
]


def _script(monkeypatch, titulo: str, texto: str) -> str:
    """O comando que iria ao powershell.exe, sem abrir processo nem mostrar notificação."""
    visto = {}
    monkeypatch.setattr(winotify, "_run_ps", lambda *, file="", command="": visto.update(c=command))
    assert modulo.notify(titulo, texto) is True
    return visto["c"]


def _no_powershell(script: str) -> list[str]:
    """Roda o trecho até o XML carregado e a etiqueta e devolve [título, mensagem, etiqueta]. Nada é exibido."""
    antes, resto = script.split("$SerializedXml = New-Object")
    modelo = "$Template" + antes.split("$Template", 1)[1]
    etiqueta = next(x for x in resto.splitlines() if x.startswith("$Toast.Tag"))
    prova = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8\n$Toast = @{}\n" + modelo + "\n[xml]$x = $Template\n"
             + etiqueta + "\n$x.toast.visual.binding.text | ForEach-Object { $_.InnerText }\n$Toast.Tag\n")
    r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", prova], capture_output=True, encoding="utf-8",
                       timeout=60, check=True)
    assert not r.stderr, r.stderr
    return r.stdout.splitlines()


@pytest.mark.skipif(sys.platform != "win32", reason="precisa do powershell.exe")
def test_powershell_mostra_o_texto_identico_e_nao_executa(monkeypatch):
    for texto in TEXTOS:
        esperado = " ".join(texto.split("\n"))
        titulo, mensagem, etiqueta = _no_powershell(_script(monkeypatch, texto, texto))
        assert (titulo, mensagem) == (esperado, esperado)
        assert len(etiqueta) == 16 and etiqueta.isalnum()
