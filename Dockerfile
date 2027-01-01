# JARVIS no modo servidor (VM Linux, ARM64 ou x86-64), atrás do Caddy. No PC continue usando start-jarvis.bat.
#
#   docker buildx build --platform linux/arm64 -t jarvis-servidor:arm64 .
#
# O HUD é compilado no estágio "hud", na arquitetura de quem compila (o resultado é JS/CSS, igual em qualquer CPU),
# e só o dist entra na imagem final. Segredos e dados nunca entram na imagem: vêm do .env e do volume /srv/jarvis.

FROM --platform=$BUILDPLATFORM node:22-alpine AS hud
WORKDIR /hud
COPY jarvis-hud/package.json jarvis-hud/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY jarvis-hud/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY jarvis/ jarvis/
RUN pip install ".[painel]"
COPY config/apps.json config/fontes_fiscais.json config/clientes_fontes.json config/marcos_reforma.json config/
# só os .json dos perfis (nome, porta, módulos; nunca segredos): os .env dos perfis ficam fora
COPY config/perfis/*.json config/perfis/
COPY --from=hud /hud/dist jarvis-hud/dist

# Usuário sem privilégio; dados, logs, base de conhecimento e entregas ficam no volume /srv/jarvis.
RUN useradd --system --uid 10001 --home-dir /srv/jarvis jarvis \
    && mkdir -p /srv/jarvis/dados /srv/jarvis/logs /srv/jarvis/arquivo /srv/jarvis/conhecimento \
    && chown -R jarvis:jarvis /srv/jarvis
USER jarvis
ENV JARVIS_MODO=servidor \
    JARVIS_HOST=0.0.0.0 \
    JARVIS_PORT=8000 \
    JARVIS_DATA_DIR=/srv/jarvis/dados \
    JARVIS_ARQUIVO=/srv/jarvis/arquivo \
    JARVIS_CONHECIMENTO=/srv/jarvis/conhecimento \
    JARVIS_PASTAS=/srv/jarvis/arquivo \
    JARVIS_VOZ_LOCAL=0 \
    JARVIS_PAINEL=1
VOLUME ["/srv/jarvis"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
CMD ["python", "-m", "jarvis"]
