"""
MCP 对话测试 — Claude + MCP Server 完整对话流程。

模拟生产环境：Claude 通过 MCP 协议调用工具，实现多轮对话。
用法：python test_mcp_chat.py
"""
import asyncio
import json
import sys
import os
import threading
import time

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

import anthropic
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# -------------------------------------------------------------------
# 进度监控器
# -------------------------------------------------------------------

PROGRESS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "src", "claude_agent", ".analyze_progress.json",
)


class ProgressMonitor:
    """后台线程监控 MCP Server 的分析进度文件并实时打印。"""

    def __init__(self):
        self._running = False
        self._thread = None
        self._last_msg = ""

    def start(self):
        """开始监控。"""
        self._running = True
        # 清除旧进度文件
        try:
            os.remove(PROGRESS_FILE)
        except FileNotFoundError:
            pass
        self._thread = threading.Thread(target=self._monitor, daemon=True)
        self._thread.start()

    def stop(self):
        """停止监控。"""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)

    def _monitor(self):
        while self._running:
            try:
                if os.path.exists(PROGRESS_FILE):
                    with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    current = data.get("current", 0)
                    total = data.get("total", 0)
                    title = data.get("title", "")
                    pct = data.get("percent", 0)
                    status = data.get("status", "")

                    if total > 0:
                        bar_len = 30
                        filled = int(bar_len * current / total)
                        bar = "█" * filled + "░" * (bar_len - filled)
                        msg = f"\r  📊 [{bar}] {current}/{total} ({pct:.0f}%) {title}"
                        if msg != self._last_msg:
                            print(msg, end="", flush=True)
                            self._last_msg = msg

                    if status == "done":
                        print()  # newline after progress
                        self._running = False
                        break
            except (json.JSONDecodeError, FileNotFoundError, IOError):
                pass
            time.sleep(1)


progress_monitor = ProgressMonitor()

# -------------------------------------------------------------------
# 配置
# -------------------------------------------------------------------

API_KEY = os.getenv("BMC_API_KEY", "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W")
BASE_URL = "https://bmc-llm-relay.bluemediagroup.cn"
MODEL = "claude-opus-4-6-v1"

# 从 system_prompt.py 中读取（保持一致）— 精简版，具体逻辑由 SKILL.md 提供
SYSTEM_PROMPT = """你是「爆款创意中心」的智能助手。

## 工作模式

你通过 Skill 系统获取具体业务能力。每次对话开始时：
1. 调用 `list_skills` 查看当前可用的 Skill
2. 根据用户需求，调用 `activate_skill` 激活对应 Skill
3. 激活后你会获得该 Skill 的操作手册（SKILL.md），**严格按手册执行**

## 通用规范

- 中文回复，Markdown 格式
- 如果用户打招呼，友好回复并介绍可用能力（先 list_skills）
- 如果用户需求明确，直接激活对应 Skill 并执行
- 报告生成后输出跳转链接，不在对话中输出完整报告正文
"""


def mcp_tools_to_anthropic_tools(mcp_tools) -> list:
    """将 MCP 工具列表转换为 Anthropic API 的 tools 格式。"""
    tools = []
    for t in mcp_tools:
        tools.append({
            "name": t.name,
            "description": t.description,
            "input_schema": t.inputSchema,
        })
    return tools


async def main():
    # MCP Server 路径
    server_script = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "src", "claude_agent", "mcp_server_impl.py",
    )

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[server_script],
    )

    print("=" * 60)
    print("  MCP 对话测试 — Claude + MCP Server")
    print("  输入消息与 Claude 对话，输入 q 退出")
    print("=" * 60)

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as mcp_session:
            await mcp_session.initialize()
            print("\n✅ MCP Server 已连接")

            # 获取工具列表
            tools_result = await mcp_session.list_tools()
            anthropic_tools = mcp_tools_to_anthropic_tools(tools_result.tools)
            print(f"📋 已加载 {len(anthropic_tools)} 个工具\n")

            # Claude 客户端
            client = anthropic.Anthropic(api_key=API_KEY, base_url=BASE_URL)

            # 对话历史
            messages = []

            while True:
                # 用户输入
                try:
                    user_input = input("\n🧑 你: ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if user_input.lower() in ("q", "quit", "exit"):
                    print("\n👋 再见！")
                    break
                if not user_input:
                    continue

                messages.append({"role": "user", "content": user_input})

                # Claude 对话循环（处理 tool_use）
                while True:
                    # 带重试的 Claude API 调用（应对 429 RPM 限制）
                    max_retries = 3
                    for attempt in range(max_retries):
                        try:
                            response = client.messages.create(
                                model=MODEL,
                                max_tokens=16000,
                                system=SYSTEM_PROMPT,
                                tools=anthropic_tools,
                                messages=messages,
                            )
                            break
                        except anthropic.RateLimitError as e:
                            wait = 30 * (attempt + 1)
                            print(f"\n  ⚠️ 触发速率限制，等待 {wait}s 后重试 ({attempt+1}/{max_retries})...")
                            import time
                            time.sleep(wait)
                            if attempt == max_retries - 1:
                                print(f"\n  ❌ 重试 {max_retries} 次仍失败，跳过本轮")
                                response = None

                    if response is None:
                        messages.pop()  # 移除本轮用户消息
                        break

                    # 收集助手回复
                    assistant_content = response.content
                    messages.append({"role": "assistant", "content": assistant_content})

                    # 输出文本部分
                    for block in assistant_content:
                        if block.type == "text":
                            print(f"\n🤖 Claude: {block.text}")

                    # 如果没有 tool_use，对话结束
                    if response.stop_reason != "tool_use":
                        break

                    # 处理工具调用
                    tool_results = []
                    for block in assistant_content:
                        if block.type == "tool_use":
                            tool_name = block.name
                            tool_args = block.input
                            tool_id = block.id

                            print(f"\n  🔧 调用工具: {tool_name}({json.dumps(tool_args, ensure_ascii=False)[:100]})")

                            # 对 analyze_materials 启动进度监控
                            if tool_name == "analyze_materials":
                                progress_monitor.start()

                            # 通过 MCP 执行工具
                            try:
                                result = await mcp_session.call_tool(tool_name, tool_args)
                                tool_output = result.content[0].text

                                # 停止进度监控
                                if tool_name == "analyze_materials":
                                    progress_monitor.stop()
                                    print()  # 确保换行

                                # 简要显示结果
                                result_data = json.loads(tool_output)
                                status = result_data.get("status", "")
                                total = result_data.get("total", "")
                                msg = result_data.get("message", "")
                                print(f"  ✅ 结果: status={status}" +
                                      (f", total={total}" if total else "") +
                                      (f", {msg}" if msg else ""))

                                tool_results.append({
                                    "type": "tool_result",
                                    "tool_use_id": tool_id,
                                    "content": tool_output,
                                })
                            except Exception as e:
                                progress_monitor.stop()
                                print(f"  ❌ 工具执行失败: {e}")
                                tool_results.append({
                                    "type": "tool_result",
                                    "tool_use_id": tool_id,
                                    "content": json.dumps({"error": str(e)}, ensure_ascii=False),
                                    "is_error": True,
                                })

                    # 将工具结果加入对话
                    messages.append({"role": "user", "content": tool_results})

            print("\n对话结束。")


if __name__ == "__main__":
    asyncio.run(main())
