"""
MCP Server: blue_query_api_docs / blue_exec_api / activate_skill / list_skills / run_python_script

职责：工具声明（schema / 路由）+ Server 组装。
业务逻辑全部委托给 blue_api_mcp_impl.py。
"""
import asyncio
import json
import logging
import os
import time
from typing import Annotated, Any, Optional

from claude_agent_sdk import tool as sdk_tool, create_sdk_mcp_server

from src.common.tool_call_ctx import CCToolCallCtx
from .blue_api_mcp_impl import (
    BlueApiCallTracker,
    list_available_skills,
    do_activate_skill,
    check_api_access,
    query_api_schema,
    do_exec_api,
    do_run_script,
    do_sandbox_bash,
    build_api_list_description,
    register_async_poll_impl,
    cancel_async_poll_impl,
)
from .dto import RegisterAsyncPollInput
from .user_interaction.mcp_tools import create_interaction_tools

logger = logging.getLogger("avp_agent_service")

# 超过此长度的 MCP tool response 将被截断，原始结果落盘
MAX_RESPONSE_LEN = 2000


# =============================================================================
# Server 工厂
# =============================================================================

def create_blue_api_mcp_server(ctx: CCToolCallCtx | None = None, tracker_state: dict | None = None):
    """创建 MCP Server 实例。

    使用 claude_agent_sdk.tool 装饰器定义工具：
      - schema 从 input_schema 参数的类型标注自动生成
      - ctx / tracker 通过闭包捕获，对 LLM 不可见
      - 返回 (McpSdkServerConfig, tracker) 元组，调用方可在 turn 结束后
        通过 tracker.to_state() 持久化到 ADK session.state。

    ctx: CCToolCallCtx 由 ClaudeSubAgent 在每次 turn 时从 ADK session.state 构造注入。
    tracker_state: 上一次 turn 保存的 tracker 状态，用于恢复跨 turn 的依赖追踪。
    """
    tracker = BlueApiCallTracker(state=tracker_state)
    _ctx: list[CCToolCallCtx | None] = [ctx]

    # ── 返回值包装（闭包，可访问 _ctx 做落盘）────────────────────────────

    def _ok(data: Any, tool_name: str = "") -> dict:
        """将结果包装为 SDK tool handler 返回格式。超长响应自动截断并落盘。"""
        text = json.dumps(data, ensure_ascii=False) if not isinstance(data, str) else data

        if len(text) > MAX_RESPONSE_LEN:
            tool_ctx = _ctx[0]
            cwd = tool_ctx.session_cwd if tool_ctx else ""
            filepath = ""
            if cwd:
                save_dir = os.path.join(cwd, "mcp_tool_call")
                try:
                    os.makedirs(save_dir, exist_ok=True)
                    ts = int(time.time() * 1000)
                    filename = f"{tool_name}_{ts}.json" if tool_name else f"tool_{ts}.json"
                    filepath = os.path.join(save_dir, filename)
                    with open(filepath, "w", encoding="utf-8") as f:
                        f.write(text)
                except Exception as e:
                    logger.warning(f"[MCP] 落盘 tool response 失败: {e}")
                    filepath = ""

            # 判断是否有错误
            is_error = False
            if isinstance(data, dict) and ("error" in data or data.get("code", 0) != 0):
                is_error = True

            truncated = text[:MAX_RESPONSE_LEN]
            if is_error:
                suffix = f"\n\n... [响应已截断，共{len(text)}字符]"
            else:
                suffix = f"\n\n... [API 调用正常完成，响应已截断，共{len(text)}字符]"
            if filepath:
                suffix += f" 完整结果已保存至: {filepath} ，如需查看请使用 Read 或 Grep 工具读取该文件。"
            text = truncated + suffix

        return {"content": [{"type": "text", "text": text}]}

    # ── 工具定义（闭包捕获 _ctx / tracker）──────────────────────────────

    async def _hitl_gate(
        api_code: str, args: dict, api_config: dict, tool_ctx: "CCToolCallCtx | None"
    ) -> str | None:
        """HITL 拦截门：need_user_approval=true 时阻塞等待用户审批。
        返回 None 表示放行，返回 str 表示拒绝消息（直接作为工具结果返回给 Claude）。
        """
        from src.tools.hitl.hitl_hook import run_hitl_check

        session_id = tool_ctx.session_id if tool_ctx else ""
        api_name = api_config.get("api_name") or api_code

        return await run_hitl_check(session_id, api_code, api_name, args)

    @sdk_tool(
        name="list_skills",
        description=(
            "列出心影（AVP）平台所有可用的业务 skill 名称及说明。\n"
            "这些 skill 是当前环境下支撑用户进行业务操作的核心能力，"
            "涵盖混剪工程、漫剧创作等心影平台业务领域。\n"
            "调用后可根据返回的 skill 列表决定需要激活哪些 skill。"
        ),
        input_schema={},
    )
    async def list_skills_tool(args):
        tool_ctx = _ctx[0]
        user_uid = tool_ctx.user_uid if tool_ctx else None
        return _ok({"skills": list_available_skills(user_uid=user_uid)}, tool_name="list_skills")

    @sdk_tool(
        name="activate_skill",
        description=(
            "激活指定的心影平台业务 skill，将技能文件加载到本地工作目录，并解锁对应的 api_code。\n"
            "激活后可通过 Skill 工具（/技能名）获取详细操作指引，"
            "并通过 blue_exec_api 调用该 skill 下的业务 API（执行前需先用 blue_query_api_docs 查询接口文档）。"
        ),
        input_schema={
            "skill_names": Annotated[list[str], "要激活的 skill 名称列表，如 ['anime', 'mix-project']"],
        },
    )
    async def activate_skill_tool(args):
        tool_ctx = _ctx[0]
        session_cwd = tool_ctx.session_cwd if tool_ctx else ""
        user_uid = tool_ctx.user_uid if tool_ctx else None
        result = do_activate_skill(
            args.get("skill_names", []), tracker,
            session_cwd=session_cwd, user_uid=user_uid,
        )
        # 动态更新 query/exec 工具描述，下次 list_tools 时 LLM 看到已激活的 api_code
        _refresh_api_descriptions()
        return _ok(result, tool_name="activate_skill")

    @sdk_tool(
        name="blue_query_api_docs",
        description=(
            "查询指定 api_code 的接口文档（参数结构、请求/响应 schema、依赖关系等）。\n"
            "本工具不会调用远程 API，仅返回本地注册表中的接口定义信息。\n"
            "在调用 blue_exec_api 之前，必须先用本工具查询同一 api_code，了解参数要求。\n"
            "需先通过 activate_skill 激活对应业务 skill 后才可使用。"
        ),
        input_schema={
            "api_code": Annotated[str, "API唯一编码"],
        },
    )
    async def blue_query_tool(args):
        tool_ctx = _ctx[0]
        api_code = args["api_code"]

        err, api_config = check_api_access(api_code, tool_ctx, tracker, skip_depends=True)
        if err:
            return _ok(err, tool_name=f"blue_query_api_docs_{api_code}")

        result = query_api_schema(api_code, tracker, api_config)
        return _ok(result, tool_name=f"blue_query_api_docs_{api_code}")

    @sdk_tool(
        name="blue_exec_api",
        description=(
            "心影平台通用 API 调用接口。根据 api_code 执行实际的远程 API 请求（查询数据/创建/更新/删除），自动校验前置依赖。\n"
            "调用前必须先用 blue_query_api_docs 查询同一 api_code 的接口文档。\n"
            "需先通过 activate_skill 激活对应业务 skill 后才可使用。\n"
            "注意：user_uid / project_id 等身份信息由系统自动注入，无需传递。"
        ),
        input_schema={
            "api_code": Annotated[str, "API唯一编码"],
            "body": Annotated[dict, "请求参数（身份参数由系统自动注入，无需传递）"],
        },
    )
    async def blue_exec_tool(args):
        tool_ctx = _ctx[0]
        api_code = args["api_code"]

        err, api_config = check_api_access(api_code, tool_ctx, tracker, require_query_first=True)
        if err:
            return _ok(err, tool_name=f"blue_exec_api_{api_code}")

        # ── HITL 拦截：need_user_approval=true 时阻塞等待用户审批 ──
        if api_config.get("need_user_approval"):
            hitl_result = await _hitl_gate(api_code, args, api_config, tool_ctx)
            if hitl_result is not None:
                # 返回 deny 消息给 Claude
                return _ok(hitl_result, tool_name=f"blue_exec_api_{api_code}")

        result = do_exec_api(api_code, args.get("body", {}), tool_ctx, tracker, api_config)
        return _ok(result, tool_name=f"blue_exec_api_{api_code}")

    @sdk_tool(
        name="run_python_script",
        description=(
            "在沙箱子进程中执行 Python 脚本文件。适合批量数据处理、循环调用 API 等场景。\n"
            "使用步骤：\n"
            "  1. 先用 Write 工具将 Python 代码写入 .py 文件\n"
            "  2. 调用本工具传入脚本文件路径执行\n"
            "脚本中可使用 call_tool() 调用已注册的执行类 API：\n"
            "  result = call_tool('blue_exec_api', api_code='...', body={...})\n"
            "也可直接用 api_code 调用：\n"
            "  result = call_tool('llm_chat', body={...})\n"
            "预装库：json, re, urllib, collections, math\n"
            "限制：120s超时，禁止 subprocess/os.system，工具调用串行执行"
        ),
        input_schema={
            "script_path": Annotated[str, "要执行的 Python 脚本绝对路径（先用 Write 工具创建）"],
            "script_args": Annotated[Optional[list[str]], "传递给脚本的命令行参数列表（可选），脚本中通过 sys.argv[1:] 获取"],
        },
    )
    async def run_script_tool(args):
        tool_ctx = _ctx[0]
        script_args = args.get("script_args")
        result = await do_run_script(args["script_path"], tool_ctx, script_args=script_args)
        return _ok(result, tool_name="run_python_script")

    # wait 工具的轮询计数器
    _wait_state = {"count": 0, "total_seconds": 0}

    @sdk_tool(
        name="blue_api_wait",
        description=(
            "等待指定秒数后返回。用于异步任务的轮询间隔，避免使用 Bash sleep。\n"
            "典型用法：提交异步任务后，循环调用 wait + query API 直到任务完成。\n"
            "注意：仅在用户明确要求轮询时使用，默认应依赖回调机制。"
        ),
        input_schema={
            "seconds": Annotated[int, "等待秒数，建议 60~300"],
        },
    )
    async def wait_tool(args):
        import asyncio
        seconds = max(10, min(args.get("seconds", 60), 600))
        await asyncio.sleep(seconds)
        _wait_state["count"] += 1
        _wait_state["total_seconds"] += seconds
        count = _wait_state["count"]
        total = _wait_state["total_seconds"]
        total_min = total / 60
        return _ok({
            "waited": seconds,
            "poll_count": count,
            "total_waited_seconds": total,
            "message": (
                f"已等待 {seconds} 秒（本轮第 {count} 次轮询，累计等待 {total_min:.1f} 分钟）。"
                f"请调用对应的 query API 查询任务最新状态。"
            ),
        }, tool_name="blue_api_wait")

    @sdk_tool(
        name="sandbox_bash",
        description=(
            "在安全沙箱中执行 shell 命令。功能等同于 Bash 工具，但命令在隔离沙箱环境中运行。\n"
            "沙箱已预装 Python 3.12、Node.js 20、pip、npm 以及常用系统工具。\n"
            "工作目录为当前会话的工作空间目录，与 run_python_script 共享文件系统。\n"
            "用法示例：\n"
            "  - 安装依赖: pip install pandas\n"
            "  - 运行脚本: python3 script.py\n"
            "  - 文件操作: ls -la\n"
            "  - Node.js: node -e 'console.log(1+1)'\n"
            "超时限制 120 秒。"
        ),
        input_schema={
            "command": Annotated[str, "要执行的 shell 命令"],
        },
    )
    async def sandbox_bash_tool(args):
        tool_ctx = _ctx[0]
        result = await do_sandbox_bash(args["command"], tool_ctx)
        return _ok(result, tool_name="sandbox_bash")

    # ── 动态描述刷新 ──────────────────────────────────────────────────────

    def _refresh_api_descriptions():
        """激活 skill 后更新 query/exec 工具描述，让 LLM 看到最新的 api_code 列表。"""
        api_list = build_api_list_description(tracker)
        if not api_list:
            return
        blue_query_tool.description = (
            "查询指定 api_code 的接口文档（参数结构、请求/响应 schema、依赖关系等）。\n"
            "本工具不会调用远程 API，仅返回本地注册表中的接口定义信息。\n"
            "在调用 blue_exec_api 之前，必须先用本工具查询同一 api_code，了解参数要求。\n"
            "需先通过 activate_skill 激活对应业务 skill 后才可使用。\n"
            f"已激活的 api_code:\n{api_list}"
        )
        blue_exec_tool.description = (
            "心影平台通用执行接口。根据 api_code 执行创建/更新/删除/查询等操作，自动校验前置依赖。\n"
            "需先通过 activate_skill 激活对应业务 skill 后才可使用。\n"
            "注意：user_uid / project_id 等身份信息由系统自动注入，无需传递。\n"
            f"已激活的 api_code:\n{api_list}"
        )

    # ── 异步轮询工具 ─────────────────────────────────────────────────────

    @sdk_tool(
        name="register_async_poll",
        description=(
            "注册后台异步轮询任务。调用 exec API 提交异步任务后，"
            "若该接口没有回调（callback_enabled 不为 true），可调用本工具让系统后台自动轮询查询 API，"
            "任务完成时系统会自动唤醒本 session 继续工作。\n"
            "使用后应立即告知用户并结束当前轮次，不要再调用 blue_api_wait。\n"
            "completion_config 格式:\n"
            "  单条件: {\"field\":\"data.state\",\"op\":\"eq\",\"value\":\"success\"}\n"
            "  多条件(OR): {\"any_of\":[{\"field\":\"data.state\",\"op\":\"eq\",\"value\":\"success\"},{\"field\":\"data.state\",\"op\":\"eq\",\"value\":\"failed\"}]}\n"
            "支持的 op: eq / ne / in / not_in / exists / contains"
        ),
        input_schema={
            "query_api_code": Annotated[str, "要轮询的查询 API code"],
            "query_params": Annotated[dict, "查询 API 的业务参数（user_uid 由系统注入，不要传）"],
            "completion_config": Annotated[dict, "完成条件 JSON"],
            "exec_api_code": Annotated[str, "触发轮询的 exec API code（仅作上下文记录）"],
            "exec_api_response": Annotated[dict, "exec API 的返回结果（用于恢复时展示上下文）"],
            "poll_interval": Annotated[int, "轮询间隔秒数，建议 30~120，默认 30"],
            "max_polls": Annotated[int, "最大轮询次数，超过则判为 timeout，建议 30~120，默认 60"],
            "delay_minutes": Annotated[int, "延迟启动轮询的分钟数，0 表示立即开始（默认 0）。适用于已知任务需要较长时间才开始产出结果的场景，延迟期间不轮询"],
            "context_message": Annotated[str, "可选：告诉下一轮自己当前处于什么工作流位置"],
        },
    )
    async def register_async_poll_tool(args):
        tool_ctx = _ctx[0]
        inp = RegisterAsyncPollInput.from_args(args)
        result = register_async_poll_impl(inp, tool_ctx)
        return _ok(result, tool_name="register_async_poll")

    @sdk_tool(
        name="cancel_async_poll",
        description="取消一个后台轮询任务。传入 register_async_poll 返回的 poll_id。",
        input_schema={
            "poll_id": Annotated[str, "register_async_poll 返回的 poll_id"],
        },
    )
    async def cancel_async_poll_tool(args):
        tool_ctx = _ctx[0]
        result = cancel_async_poll_impl(args.get("poll_id", ""), tool_ctx)
        return _ok(result, tool_name="cancel_async_poll")

    # ── 交互类工具 ─────────────────────────────────────────────────────────

    interaction_tools = create_interaction_tools(ctx_ref=_ctx, tracker=tracker)

    # ── 构建 server config ────────────────────────────────────────────────

    all_tools = [
        list_skills_tool, activate_skill_tool, blue_query_tool, blue_exec_tool,
        run_script_tool, sandbox_bash_tool,
        register_async_poll_tool, cancel_async_poll_tool,
        # wait_tool — 保留代码但不注册，功能可由 sandbox_bash/Bash sleep 替代
    ] + interaction_tools
    server_config = create_sdk_mcp_server(name="blue-api", tools=all_tools)

    return server_config, tracker
