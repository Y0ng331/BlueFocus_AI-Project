"""claude_agent 模块

将 Claude Code SDK 包装为 Google ADK BaseAgent（LlmAgent），
使其可作为 root_agent 的子代理参与多 Agent 编排。

模块结构：
- claude_agent.py    — 核心：生命周期管理、SDK 调用、状态桥接
- claude_adaptor.py  — 纯转换层：Claude SDK 消息 → ADK Event
- system_prompt.py   — 系统提示词
- mcp_server.py      — MCP Server 配置
- mcp_server_impl.py — MCP Server 实现（报告 skills）
"""
from .claude_agent import claude_report_agent

__all__ = ["claude_report_agent"]