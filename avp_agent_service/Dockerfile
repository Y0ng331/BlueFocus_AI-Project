FROM python:3.12-slim

# ── 系统依赖 + Node.js (Claude Code CLI 需要) ──
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        curl \
        gcc \
        libpq-dev \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && npm install -g @anthropic-ai/claude-code@2.1.87 \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ── Python 依赖 ──
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# 内部监控 SDK（bf_pylibs，内部 PyPI 在 Docker 构建时不可达）
# 通过 build context "venv_packages" 从宿主 .venv 复制
COPY --from=venv_packages bf_pylibs /usr/local/lib/python3.12/site-packages/bf_pylibs
COPY --from=venv_packages bf_pylibs-0.4.2.dist-info /usr/local/lib/python3.12/site-packages/bf_pylibs-0.4.2.dist-info

# ── 项目文件 ──
COPY . .

# ── 日志 & CC session 目录 ──
RUN mkdir -p logs /data/avp-agent/cc_sessions

# ── 跳过 Claude Code onboarding ──
RUN cat > /root/.claude.json << 'CLAUDE_JSON'
{
  "hasCompletedOnboarding": true
}
CLAUDE_JSON

EXPOSE 8018

# ────────────────────────────────────────────────────────────
# 卷挂载说明（docker run / docker-compose 时使用）
#
# 必须挂载的卷：
#   1. CC session 工作目录 — 脚本产出、技能文件、沙箱同步源
#      -v /data/avp-agent/cc_sessions:/data/avp-agent/cc_sessions
#
#   2. Claude Code 项目配置（CLAUDE.md、settings、memory 等）
#      -v /data/avp-agent/claude-projects:/root/.claude/projects
#
#   3. 宿主机 skill 目录（用户自建 skill，按 user_uid 隔离，对应 config avp_agent_skills_dir）
#      -v /data/avp-agent/skills:/data/avp-agent/skills
#
# 可选挂载：
#   4. 配置文件覆盖（使用生产配置）
#      -v ./conf/config.prod.conf:/app/conf/config.conf
#
#   5. Google 服务账号
#      -v ./conf/vertex_auth.json:/app/conf/vertex_auth.json
#
#   6. 日志持久化
#      -v /data/avp-agent/logs:/app/logs
#
# docker run 示例：
#   docker run -d --name avp-agent \
#     -p 8018:8018 \
#     -v /data/avp-agent/cc_sessions:/data/avp-agent/cc_sessions \
#     -v /data/avp-agent/claude-projects:/root/.claude/projects \
#     -v /data/avp-agent/skills:/data/avp-agent/skills \
#     -v ./conf/config.prod.conf:/app/conf/config.conf \
#     -v ./conf/vertex_auth.json:/app/conf/vertex_auth.json \
#     -e E2B_API_KEY=e2b_xxx \
#     -e ANTHROPIC_API_KEY=sk-xxx \
#     avp-agent-service
#
# docker compose 示例见 docker-compose.yml
# ────────────────────────────────────────────────────────────

CMD ["python", "avp_agent_service.py"]
