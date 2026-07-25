"""
Skill Creator 专属 MCP Server

在通用 blue-api server 基础上追加 3 个 skill_creator 专属工具：
  - list_api_categories — 浏览 API 分类
  - browse_apis — 按分类查看 API 详情
  - publish_skill — 发布 skill 到宿主机

通过独立 MCP server 隔离，仅在 ClaudeSkillCreatorAgent 中注册。
"""
import json
from typing import Annotated

from claude_agent_sdk import tool as sdk_tool, create_sdk_mcp_server

from src.common.tool_call_ctx import CCToolCallCtx
from .blue_api_mcp_server import create_blue_api_mcp_server
from .blue_api_mcp_impl import (
    list_api_categories_impl,
    browse_apis_impl,
    do_publish_skill,
)


def create_skill_creator_mcp_server(ctx: CCToolCallCtx | None = None, tracker_state: dict | None = None):
    """创建 skill_creator 专属 MCP Server。

    包含通用 blue-api server 的全部工具 + 3 个 skill_creator 专属工具。
    tracker 自动启用 wildcard 模式（所有 API 可用）。

    返回 (base_server_config, creator_server_config, tracker)。
    """
    # 复用通用 server
    base_server_config, tracker = create_blue_api_mcp_server(ctx, tracker_state)

    # 强制 wildcard：skill_creator 需访问所有 API
    tracker.activate(["*"])

    # _ctx 引用与 base server 共享（闭包捕获同一 ctx_ref 不可行，需要新建）
    _ctx_ref: list[CCToolCallCtx | None] = [ctx]

    def _ok(data, tool_name: str = "") -> dict:
        text = json.dumps(data, ensure_ascii=False) if not isinstance(data, str) else data
        return {"content": [{"type": "text", "text": text}]}

    # ── skill_creator 专属工具 ──────────────────────────────────────────

    @sdk_tool(
        name="list_api_categories",
        description=(
            "列出心影平台所有已注册 API 的分类及数量。\n"
            "用于在创建 skill 时浏览可用的 API 资源，按分类渐进式加载。"
        ),
        input_schema={},
    )
    async def list_api_categories_tool(args):
        result = list_api_categories_impl()
        return _ok(result, tool_name="list_api_categories")

    @sdk_tool(
        name="browse_apis",
        description=(
            "按分类浏览心影平台已注册的 API 列表。\n"
            "返回指定分类下所有 API 的摘要信息（api_code、类型、描述、依赖、回调支持）。\n"
            "需先调用 list_api_categories 获取可用分类名。"
        ),
        input_schema={
            "category": Annotated[str, "API 分类名，通过 list_api_categories 获取"],
        },
    )
    async def browse_apis_tool(args):
        result = browse_apis_impl(args["category"])
        return _ok(result, tool_name="browse_apis")

    @sdk_tool(
        name="publish_skill",
        description=(
            "将当前 workspace 中创建的 skill 发布到宿主机持久目录。\n"
            "发布后的 skill 可被后续 session 通过 list_skills 发现并 activate_skill 激活。\n"
            "skill 文件应先用 Write 工具写到 {session_cwd}/agent_skills/{skill_name}/ 下。"
        ),
        input_schema={
            "skill_name": Annotated[str, "要发布的 skill 名称（workspace/agent_skills/ 下的目录名）"],
        },
    )
    async def publish_skill_tool(args):
        tool_ctx = _ctx_ref[0]
        result = do_publish_skill(args["skill_name"], tool_ctx)
        return _ok(result, tool_name="publish_skill")

    # 构建独立的 skill-creator MCP server（仅含 3 个专属工具）
    creator_server_config = create_sdk_mcp_server(
        name="skill-creator",
        tools=[list_api_categories_tool, browse_apis_tool, publish_skill_tool],
    )

    return base_server_config, creator_server_config, tracker
