"""Configuração central, lida do ambiente (.env). Nenhuma credencial fica no código."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field

from .perfil import pasta_dados, perfil_ativo, preparar_ambiente

ROOT = Path(__file__).resolve().parent.parent
# Motor único: ambiente > config/perfis/<id>.env > config/perfis/<id>.json > .env comum (ver jarvis/perfil.py)
preparar_ambiente(ROOT)


def _env(name: str, default: str) -> str:
    return os.getenv(name, default).strip()


def var_chave_agente(agente_id: str) -> str:
    """Variável da chave da Anthropic só de um agente: JARVIS_AGENTE_<ID>_API_KEY."""
    return f"JARVIS_AGENTE_{agente_id.upper()}_API_KEY"


class Settings(BaseModel):
    # local (padrão): API em 127.0.0.1 com token no HUD. servidor: numa VM atrás do Caddy, com login (senha + TOTP)
    # e sem as ferramentas que leem ou mexem no PC (ver jarvis/api/login.py)
    modo: str = Field(default_factory=lambda: _env("JARVIS_MODO", "local"))
    host: str = Field(default_factory=lambda: _env("JARVIS_HOST", "127.0.0.1"))
    port: int = Field(default_factory=lambda: int(_env("JARVIS_PORT", "8000")))
    cors_origins: list[str] = Field(
        default_factory=lambda: _env("JARVIS_CORS", "http://localhost:5299,http://127.0.0.1:5299").split(",")
    )
    # dados/ no principal e dados-<perfil>/ nos outros, salvo JARVIS_DATA_DIR (o .env do perfil aponta a pasta antiga)
    data_dir: Path = Field(default_factory=lambda: Path(_env("JARVIS_DATA_DIR",
                                                             str(pasta_dados(perfil_ativo(), ROOT)))))

    model_simple: str = Field(default_factory=lambda: _env("JARVIS_MODELO_SIMPLES", "claude-haiku-5-5"))
    model_medium: str = Field(default_factory=lambda: _env("JARVIS_MODELO_MEDIO", "claude-sonnet-5-5"))
    model_complex: str = Field(default_factory=lambda: _env("JARVIS_MODELO_COMPLEXO", "claude-opus-5-5"))
    model_fable: str = Field(default_factory=lambda: _env("JARVIS_MODELO_FABLE", "claude-fable-5-2"))
    fable_pontos: int = Field(default_factory=lambda: int(_env("JARVIS_FABLE_PONTOS", "4")))
    max_tokens: int = Field(default_factory=lambda: int(_env("JARVIS_MAX_TOKENS", "16000")))
    monthly_budget_usd: float = Field(default_factory=lambda: float(_env("JARVIS_BUDGET_USD", "30")))
    economy_threshold: float = 0.8

    user_name: str = Field(default_factory=lambda: _env("JARVIS_NOME", "Senhor"))
    # perfil deste processo (config/perfis/<id>.json); o /health o informa
    perfil: str = Field(default_factory=perfil_ativo)
    # nome deste JARVIS (prompt, saudação falada e HUD, que o lê em /health); cada perfil tem o seu padrão
    assistente: str = Field(default_factory=lambda: _env("JARVIS_ASSISTENTE", "JARVIS"))
    proactive: bool = Field(default_factory=lambda: _env("JARVIS_PROATIVO", "1") != "0")
    session_idle_min: int = Field(default_factory=lambda: int(_env("JARVIS_SESSAO_OCIOSA_MIN", "30")))
    pii_salt: str = Field(default_factory=lambda: _env("JARVIS_PII_SALT", ""))
    # Redes sociais da ORGATEC (rascunhos e fila de aprovação); o perfil IurisNotitia desliga
    redes: bool = Field(default_factory=lambda: _env("JARVIS_REDES", "1") != "0")
    # HUD do perfil, mandado no /health: astro do centro (chave de jarvis-hud/src/lib/astro.js) e as sugestões da tela
    # vazia, separadas por "|" (vazio = as do HUD)
    astro: str = Field(default_factory=lambda: _env("JARVIS_ASTRO", "sol"))
    sugestoes: list[str] = Field(
        default_factory=lambda: [s.strip() for s in _env("JARVIS_SUGESTOES", "").split("|") if s.strip()])
    # Etapa 2: escuta por voz local (microfone → "Jarvis" → Whisper → fala), sem o HUD. Desligada por padrão.
    voz_local: bool = Field(default_factory=lambda: _env("JARVIS_VOZ_LOCAL", "0") == "1")
    # Painel fiscal do HUD (card tributário e card do cliente): 1 liga rotas e coleta; o perfil tributario liga.
    painel: bool = Field(default_factory=lambda: _env("JARVIS_PAINEL", "0") == "1")
    fiscal_intervalo_min: int = Field(default_factory=lambda: int(_env("JARVIS_FISCAL_INTERVALO_MIN", "360")))
    clientes_intervalo_min: int = Field(default_factory=lambda: int(_env("JARVIS_CLIENTES_INTERVALO_MIN", "1440")))
    # Etapa 3: agentes subordinados ativos (separados por vírgula); vazio ou 0 desliga a camada inteira. O perfil
    # tributario liga o agente tributario.
    agentes: list[str] = Field(default_factory=lambda: [
        a.strip() for a in _env("JARVIS_AGENTES", "").split(",") if a.strip() and a.strip() != "0"])
    agentes_espera_s: float = Field(default_factory=lambda: float(_env("JARVIS_AGENTES_ESPERA_S", "20")))
    # Trilhum (perfil trilhum): agenda, planos e progresso do Trilhum, só leitura. 1 liga as ferramentas trilhum_*.
    estudos: bool = Field(default_factory=lambda: _env("JARVIS_ESTUDOS", "0") == "1")
    # Só Trilhum (perfil trilhum): só o Trilhum e o Direito, com a base jurídica que o JARVIS-IurisNotitia abastece;
    # não lê nem mexe no Windows (sem arquivos, disco, programas, CPU/RAM, web nem sandbox). Desligado no principal.
    so_trilhum: bool = Field(default_factory=lambda: _env("JARVIS_SO_TRILHUM", "0") == "1")
    areas_juridicas: list[str] = Field(
        default_factory=lambda: [a for a in _env("JARVIS_AREAS", "juridico,oab,tributario").split(",") if a.strip()])
    # Aluno do Trilhum ULTRA (uma instância por aluno): plano do JARVIS (haiku, sonnet, opus, fable ou router; vazio =
    # o dono, sem plano) e o teto mensal = preço do plano x fração / câmbio (JARVIS_BUDGET_USD só pode baixar)
    plano_jarvis: str = Field(default_factory=lambda: _env("JARVIS_PLANO", ""))
    cambio: float = Field(default_factory=lambda: float(_env("JARVIS_CAMBIO", "5.5")))
    teto_fracao: float = Field(default_factory=lambda: float(_env("JARVIS_TETO_FRACAO", "0.5")))
    # Avisos pelo WhatsApp 30 min antes de cada bloco (0 = desligado)
    whatsapp_avisos: bool = Field(default_factory=lambda: _env("JARVIS_WHATSAPP_AVISOS", "0") == "1")

    def coach(self) -> bool:
        """Coach de constância nas conversas: ligado por padrão para um aluno (JARVIS_PLANO), opcional para o dono."""
        return _env("JARVIS_COACH", "1" if self.plano_jarvis else "0") == "1"

    def whatsapp_destino(self) -> tuple[str, str]:
        """Número e data do consentimento (LGPD) do aluno. No Trilhum ficam em assinantes/{uid}.whatsapp e
        whatsappConsentimento (Firestore); sem JARVIS_TRILHUM_UID, valem estes. Lidos na hora: fora do repr."""
        return _env("JARVIS_WHATSAPP_NUMERO", ""), _env("JARVIS_WHATSAPP_CONSENTIMENTO", "")

    def firebase(self) -> tuple[str, str, str, str]:
        """Firestore do Trilhum (sync/{uid} e assinantes/{uid}, só leitura): uid do aluno (o código que ele copia no
        app), projeto, arquivo da conta de serviço (fora do Git) e, no modo teste, o emulador local (127.0.0.1:8085,
        projeto demo-trilhum). Com o uid, o progresso, o número e o consentimento vêm de lá e a configuração local do
        WhatsApp é ignorada. Lidos do ambiente na hora: não são campos, então não aparecem no repr."""
        return (_env("JARVIS_TRILHUM_UID", ""), _env("JARVIS_FIREBASE_PROJETO", "trilha-estudos-2026"),
                _env("JARVIS_FIREBASE_CREDENCIAIS", ""), _env("JARVIS_FIRESTORE_EMULADOR", ""))

    def whatsapp_dry_run(self) -> bool:
        """1 (padrão) = os avisos só vão para o log, mesmo com a conta da Meta configurada."""
        return _env("JARVIS_WHATSAPP_DRY_RUN", "1") != "0"

    def whatsapp_antecedencia_min(self) -> int:
        return int(_env("JARVIS_WHATSAPP_ANTECEDENCIA_MIN", "30"))

    def whatsapp_feriado(self) -> bool:
        """1 (padrão) = avisa nos feriados (o Trilhum mantém os blocos); 0 = não avisa."""
        return _env("JARVIS_WHATSAPP_FERIADO", "1") != "0"

    def meta_whatsapp(self) -> tuple[str, str, str, str, str]:
        """Meta Cloud API: token, id do número, nome do modelo aprovado, idioma e versão da Graph API."""
        return (_env("JARVIS_META_TOKEN", ""), _env("JARVIS_META_NUMERO_ID", ""), _env("JARVIS_META_MODELO", ""),
                _env("JARVIS_META_IDIOMA", ""), _env("JARVIS_META_VERSAO", ""))

    def chave_agente(self, agente_id: str) -> str:
        """Chave da Anthropic só do agente ("" = usa a do JARVIS). Lida do ambiente na hora: não é campo, então não
        aparece no repr nem no model_dump."""
        return _env(var_chave_agente(agente_id), "")

    @property
    def servidor(self) -> bool:
        return self.modo == "servidor"

    def login_servidor(self) -> tuple[str, str]:
        """Modo servidor: hash da senha (python -m jarvis.api.login) e segredo TOTP em base32. Lidos do ambiente na
        hora: não são campos, então não aparecem no repr nem no model_dump."""
        return _env("JARVIS_SENHA_HASH", ""), _env("JARVIS_TOTP_SEGREDO", "")

    def proxies_confiaveis(self) -> list[str]:
        """IPs ou redes (CIDR) do proxy reverso cujo X-Forwarded-For vale para contar tentativas de login por origem."""
        return [p.strip() for p in _env("JARVIS_PROXIES_CONFIAVEIS", "").split(",") if p.strip()]

    def tool_roots(self) -> list[Path]:
        """Pastas que as ferramentas podem ler: JARVIS_PASTAS (separadas por ;) ou as pastas pessoais."""
        custom = _env("JARVIS_PASTAS", "")
        if custom:
            cands = [Path(c) for c in custom.split(";") if c.strip()]
        else:
            h = Path.home()
            cands = [h / "Documents", h / "Documentos", h / "OneDrive" / "Documentos", h / "Downloads",
                     h / "Desktop", h / "OneDrive" / "Desktop", h / "OneDrive" / "Área de Trabalho", ROOT]
        archive = self.archive_dir()
        if archive.exists():
            cands.append(archive)
        return [c.resolve() for c in cands if c.exists()]

    def archive_dir(self) -> Path:
        """Destino dos movimentos (reversíveis) do JARVIS: JARVIS_ARQUIVO ou D:\\JARVIS-Arquivo."""
        return Path(_env("JARVIS_ARQUIVO", "D:\\JARVIS-Arquivo"))

    def knowledge_dir(self) -> Path:
        """Base de conhecimento do especialista (leis e documentos): JARVIS_CONHECIMENTO ou D:\\JARVIS-Conhecimento."""
        return Path(_env("JARVIS_CONHECIMENTO", "D:\\JARVIS-Conhecimento"))

    def trilhum_dir(self) -> Path:
        """Projeto do Trilhum (planos de estudo, só leitura): JARVIS_TRILHUM_DIR ou D:\\01_Projetos_Ativos\\Geladeira\\edtech-ai-platform\\trilhum."""
        return Path(_env("JARVIS_TRILHUM_DIR", "D:\\01_Projetos_Ativos\\Geladeira\\edtech-ai-platform\\trilhum"))

    def trilhum_plano(self) -> str:
        """Plano usado quando o pedido não diz qual (JARVIS_TRILHUM_PLANO); vazio = o em andamento."""
        return _env("JARVIS_TRILHUM_PLANO", "")

    def agentes_dir(self) -> Path:
        """Entregas dos agentes (laudos), uma subpasta por agente: <JARVIS_ARQUIVO>\\Agentes."""
        return self.archive_dir() / "Agentes"

    def voz_dir(self) -> Path:
        """Modelos de voz e gravações de teste, fora do repositório: JARVIS_VOZ_DIR ou D:\\JARVIS-Voz."""
        return Path(_env("JARVIS_VOZ_DIR", "D:\\JARVIS-Voz"))

    def fontes_fiscais(self) -> Path:
        """Fontes oficiais do card tributário: JARVIS_FONTES_FISCAIS ou config/fontes_fiscais.json."""
        return Path(_env("JARVIS_FONTES_FISCAIS", str(ROOT / "config" / "fontes_fiscais.json")))

    def move_roots(self) -> list[Path]:
        """De onde o JARVIS pode mover/mandar para a Lixeira: pastas pessoais, nunca o projeto nem o arquivo."""
        excluir = {ROOT.resolve(), self.archive_dir().resolve() if self.archive_dir().exists() else None}
        return [r for r in self.tool_roots() if r not in excluir]

    @property
    def db_path(self) -> Path:
        return self.data_dir / "jarvis.db"

    def api_token(self) -> str:
        """Token do HUD: JARVIS_TOKEN do ambiente ou um gerado e guardado em dados/.token."""
        token = _env("JARVIS_TOKEN", "")
        if token:
            return token
        path = self.data_dir / ".token"
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        token = secrets.token_urlsafe(32)
        path.write_text(token, encoding="utf-8")
        return token

    def salt(self) -> str:
        """Salt de pseudonimização: do ambiente ou persistido localmente (estável entre sessões)."""
        if self.pii_salt:
            return self.pii_salt
        path = self.data_dir / ".pii_salt"
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        salt = secrets.token_hex(16)
        path.write_text(salt, encoding="utf-8")
        return salt


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings
