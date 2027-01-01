"""python -m jarvis [--perfil ID] — sobe a API local (que também serve o HUD buildado)."""

import argparse
import os
import sys


def argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m jarvis", description="Sobe a API do JARVIS e o HUD buildado.")
    p.add_argument("--perfil", help="perfil deste processo (config/perfis/<id>.json); vence o JARVIS_PERFIL do ambiente")
    return p.parse_args(argv)


def main() -> None:
    args = argumentos()
    if args.perfil:
        # antes de importar a configuração, que monta o ambiente do perfil na importação
        os.environ["JARVIS_PERFIL"] = args.perfil

    import uvicorn

    from .api.server import create_app
    from .config import ROOT, get_settings
    from .perfil import sufixo

    settings = get_settings()
    # Sem console (pythonw.exe, ex.: tarefa do Agendador no logon) não há stdout/stderr e o uvicorn não sobe.
    # A saída vai para um arquivo, sem o log de acesso por requisição, para não crescer sem parar.
    sem_console = sys.stdout is None or sys.stderr is None
    if sem_console:
        (ROOT / "logs").mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(ROOT / "logs" / f"api-console{sufixo(settings.perfil)}.log", "a",  # noqa: SIM115
                                       encoding="utf-8", buffering=1)
    acesso = "login com senha + TOTP em /login" if settings.servidor else f"token em {settings.data_dir / '.token'}"
    print(f"JARVIS ({settings.perfil}) em http://{settings.host}:{settings.port}  ({acesso})")
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="info",
                access_log=not sem_console)


if __name__ == "__main__":
    main()
