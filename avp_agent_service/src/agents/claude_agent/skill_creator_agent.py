"""
ClaudeSkillCreatorAgent — 继承 ClaudeSubAgent 的 Skill 创建特化 Agent。

特化点：
  - 自动激活 wildcard 模式（所有 API 可用）
  - 启动时自动加载 avp_skill_creator skill 到 workspace（无需 AI 手动 activate）
  - 追加 skill-creator MCP server（list_api_categories / browse_apis / publish_skill）
  - 独立的 system_prompt，引导用户完成 skill 创建流程
"""
import logging

from google.adk.agents import InvocationContext
from google.adk.events import Event
from typing import AsyncGenerator

from src.agents.claude_agent.claude_agent import ClaudeSubAgent, PROJECT_CWD, BUILTIN_SKILL_NAMES
from src.agents.claude_agent.system_prompt import build_system_prompt
from src.agents.claude_agent.cc_tool_config import get_base_tools, get_allowed_tools, get_disallowed_tools
from src.common.tool_call_ctx import CCToolCallCtx
from src.tools.skill_creator_mcp_server import create_skill_creator_mcp_server
from src.tools.blue_api_mcp_impl import _copy_skill_to_workspace, _resolve_skill_dir

logger = logging.getLogger("avp_agent_service")

# skill_creator 专属工具名
_CREATOR_MCP_TOOLS = ["list_api_categories", "browse_apis", "publish_skill"]

# 必须自动加载的 skill
_AUTO_LOAD_SKILL = "avp_skill_creator"

_SKILL_CREATOR_EXTRA = """

## Skill Creator 模式

你当前处于 **Skill Creator 模式**，专门帮助用户创建自定义业务技能包（skill）。

### 模式说明

- 已自动激活 `avp_skill_creator` 技能（wildcard 模式，所有 API 均可访问）
- 技能文件已预加载到工作目录
- 你可以浏览平台所有已注册的 API，并将它们组装成新的 skill
- 用户通常会提交本地的脚本、HTTP endpoint、流程描述等素材，由你组装为平台规范格式

### 额外可用工具

| 工具 | 用途 |
|---|---|
| `list_api_categories` | 列出所有 API 分类，按分类渐进式浏览 |
| `browse_apis` | 查看指定分类下的 API 列表及详情 |
| `publish_skill` | 将创建好的 skill 发布到宿主机持久目录 |

### !! 强制要求 !!

**每次进入本模式，你必须首先执行以下操作，不得跳过：**

1. Read `.claude/skills/avp_skill_creator/SKILL.md` — 获取完整创建流程
2. Read `.claude/skills/avp_skill_creator/knowledge/skill_spec.md` — 获取编写规范
3. 按 SKILL.md 中的子技能顺序（sub_skill_01 → 05）逐步执行
4. 每进入一个子技能阶段前，Read 对应的 `sub_skill_XX/SKILL.md`

**禁止在未读取 SKILL.md 和 skill_spec.md 的情况下开始任何创建工作。**

### !! 生成质量红线 !!

你生成的 SKILL.md 是给另一个 Claude Agent 执行的操作手册。以下规则必须遵守：

1. **禁止 Python 伪代码** — 不要用 f-string、list comprehension、函数调用语法写示例
2. **禁止模糊动词** — "记住"、"保存到内存"、"遍历" 等词会误导 AI
3. **必须用 YAML 声明式格式** 写 API 调用模板和 ask_user_interact 配置
4. **必须为关键 API 提供请求/响应 JSON 示例** — 用 blue_query_api_docs 获取真实 schema
5. **异步任务必须设计合理的轮询策略** — 包含 delay_minutes、动态 max_polls 计算规则
6. **禁止要求安装外部 CLI 工具** — 不支持 `apt install`/`brew install` 等安装特定软件的指令。可以使用 Linux/macOS 内置的 bash 能力（curl、jq、awk、sed 等）
"""


class ClaudeSkillCreatorAgent(ClaudeSubAgent):
    """继承 ClaudeSubAgent，特化为 skill 创建器。

    覆盖 _create_mcp_servers 注入 skill-creator MCP server，
    覆盖 _get_tool_config 将专属工具加入 allowed_tools，
    覆盖 _build_system_prompt 追加 skill-creator 段落，
    覆盖 _run_async_impl 在启动前自动加载 avp_skill_creator skill 到 workspace。
    """

    def _build_system_prompt(self, session_cwd: str) -> str:
        """在基础 prompt（含工作空间信息）后追加 skill-creator 段落。"""
        return build_system_prompt(session_cwd) + _SKILL_CREATOR_EXTRA

    def _create_mcp_servers(self, tool_ctx: CCToolCallCtx, tracker_state: dict | None):
        base_config, creator_config, tracker = create_skill_creator_mcp_server(
            ctx=tool_ctx, tracker_state=tracker_state,
        )
        return {"blue-api": base_config, "skill-creator": creator_config}, tracker

    def _get_tool_config(self, is_local_sandbox: bool):
        tools = get_base_tools(is_local_sandbox)
        allowed = get_allowed_tools(is_local_sandbox)
        # 追加 skill-creator MCP 工具到 allowed_tools
        allowed += [f"mcp__skill-creator__{t}" for t in _CREATOR_MCP_TOOLS]
        disallowed = get_disallowed_tools(PROJECT_CWD)
        return tools, allowed, disallowed

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        """启动前自动将 avp_skill_creator skill 复制到 workspace。"""
        self._auto_load_skill(ctx)
        async for event in super()._run_async_impl(ctx):
            yield event

    @staticmethod
    def _auto_load_skill(ctx: InvocationContext) -> None:
        """将 avp_skill_creator skill 文件复制到 session workspace。"""
        from src.agents.claude_agent.claude_agent import _get_session_cwd
        session_cwd, _ = _get_session_cwd(ctx.session.id)
        if not session_cwd:
            return
        user_uid = ctx.session.state.get("user_uid")
        skill_dir = _resolve_skill_dir(_AUTO_LOAD_SKILL, user_uid=user_uid, session_cwd=session_cwd)
        if skill_dir:
            _copy_skill_to_workspace(_AUTO_LOAD_SKILL, skill_dir, session_cwd)
            logger.info(f"[SkillCreatorAgent] 自动加载 {_AUTO_LOAD_SKILL} 到 {session_cwd}")


_builtin_skill_list = "、".join(BUILTIN_SKILL_NAMES) if BUILTIN_SKILL_NAMES else "（暂无）"

claude_skill_creator_agent = ClaudeSkillCreatorAgent(
    name="claude_skill_creator_agent",
    model="claude-placeholder-not-used",
    description=(
        "AI 技能创建器 — 帮助用户设计并创建新的心影平台业务技能包（skill）。\n"
        "可浏览平台所有已注册 API，将其组合为符合规范的 skill 并发布。\n"
        f"当前已有内置技能：{_builtin_skill_list}。\n"
        "当用户想要创建、设计、搭建新的 skill / 技能包时，路由至此 agent。"
    ),
    output_key="claude_skill_creator_result",
    max_turns=200,
)
