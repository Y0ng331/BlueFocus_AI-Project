# E2B Custom Sandbox Template
# Python 3.12 + Node 20 + 常用依赖
# 构建: e2b template build --dockerfile e2b.Dockerfile --name avp-sandbox

FROM e2bdev/code-interpreter:latest

USER root

# ── 系统依赖 ──────────────────────────────────────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    jq \
    ffmpeg \
    git \
    build-essential \
    libffi-dev \
    libssl-dev \
    && rm -rf /var/lib/apt/lists/*

# ── Node.js 20 ───────────────────────────────────────────────────────
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g npm@latest

# ── Python 常用依赖 ──────────────────────────────────────────────────
RUN pip install --no-cache-dir \
    requests \
    pillow \
    pandas \
    beautifulsoup4 \
    lxml \
    aiohttp \
    pydantic \
    httpx \
    numpy \
    openpyxl \
    python-dotenv \
    PyYAML

# ── 工作空间 ─────────────────────────────────────────────────────────
RUN mkdir -p /workspace && chown -R user:user /workspace
WORKDIR /workspace

USER user
