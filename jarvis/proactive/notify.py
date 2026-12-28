"""Notificação nativa do Windows (winotify). Em outros sistemas, ou sem o pacote, vira no-op."""

from __future__ import annotations

import hashlib
import re

from loguru import logger

try:
    from winotify import Notification
except ImportError:  # fora do Windows ou sem o pacote opcional
    Notification = None


# O winotify cola o texto num bloco "@\"...\"@" do PowerShell, que expande $variável, $(comando) e crase. As aspas
# curvas entram na lista porque o PowerShell as aceita como aspas.
_ESPECIAIS_PS = re.compile("[`$\"\u201c\u201d\u201e]")
_CONTROLE = re.compile(r"[\x00-\x1f\x7f]+")


def _literal(texto: str) -> str:
    """O texto como ele é: sem quebra de linha (que fecharia o bloco), sem fechar o CDATA e com os especiais escapados."""
    t = _CONTROLE.sub(" ", texto).replace("]]>", "]]]]><![CDATA[>")
    return _ESPECIAIS_PS.sub(lambda m: "`" + m.group(0), t)


def _montar(title: str, text: str):
    n = Notification(app_id="JARVIS", title=_literal(title), msg=_literal(text[:240]))
    n.tag = hashlib.sha256(title.encode("utf-8")).hexdigest()[:16]  # o padrão é o título, que vai em outro trecho do script
    return n


def notify(title: str, text: str) -> bool:
    if Notification is None:
        return False
    try:
        _montar(title, text).show()
        return True
    except Exception as e:  # noqa: BLE001 — notificação é melhor-esforço; nunca derruba o laço
        logger.warning(f"notificação do Windows falhou: {e}")
        return False
