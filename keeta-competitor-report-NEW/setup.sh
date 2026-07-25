#!/usr/bin/env bash
# Keeta 竞品素材分析周报 - 一键安装脚本

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Keeta 竞品素材分析周报 Skill 安装 ==="

# 1. 安装 Python 依赖
echo "[1/2] 安装 Python 依赖..."
pip install -r requirements.txt

# 2. 检查 .env 配置
if [ ! -f .env ]; then
    echo "[2/2] 未检测到 .env 文件，已从模板创建..."
    cp .env.example .env
    echo ""
    echo ">>> 请编辑 .env 文件，填入你的 LLM_API_KEY <<<"
    echo "    文件路径: $SCRIPT_DIR/.env"
else
    echo "[2/2] .env 文件已存在，跳过"
fi

echo ""
echo "=== 安装完成 ==="
echo "使用方法:"
echo "  python run.py --csv <数据文件.csv> --start 2026-04-21 --end 2026-04-27"
