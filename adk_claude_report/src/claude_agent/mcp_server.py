"""
MCP Server — 报告相关 Skills 通过 MCP 工具协议暴露给 Claude。

提供 4 个工具：
- pull_materials: 拉取素材数据
- generate_report: 生成结构化报告
- modify_report: 修改报告内容
- export_report: 导出报告
"""
import json
import logging
from typing import Any

logger = logging.getLogger("adk_claude_report")


def create_report_mcp_server() -> dict:
    """创建报告 MCP Server 配置，供 ClaudeAgentOptions.mcp_servers 使用。

    返回 MCP server 配置字典，Claude Code SDK 会启动此 server 并注册工具。
    """
    import sys
    import os

    # MCP server 脚本路径
    server_script = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "mcp_server_impl.py",
    )

    return {
        "report-tools": {
            "command": sys.executable,
            "args": [server_script],
            "env": {},
        }
    }