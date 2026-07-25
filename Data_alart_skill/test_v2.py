"""
Data Alert Skill v2 — 测试脚本

方案输出型：给 brief，Claude 输出监测任务 JSON 配置，
验证输出的 JSON 结构和字段是否正确。

使用方式：
    python test_v2.py           # 交互模式
    python test_v2.py 1         # 自动测试用例 1
    python test_v2.py 2         # 自动测试用例 2
    python test_v2.py 3         # 自动测试用例 3（多轮修改）
"""

import json
import sys
import time
import io
from pathlib import Path
from datetime import datetime

# 修复 Windows 终端 GBK 编码问题
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from openai import OpenAI

# ============================================================
# API 配置
# ============================================================

API_KEY = "blueai-4FvbB9vNrMcvytLGBd45L7CGe5wFVmhj1LRqjowd05V"
BASE_URL = "https://bmc-llm-relay.bluemediagroup.cn/v1"
MODEL = "claude-opus-4-6-v1"

# ============================================================
# System Prompt（内嵌 SKILL.md）
# ============================================================


def build_system_prompt() -> str:
    """从 SKILL.md 构建 system prompt"""
    skill_path = Path(__file__).parent / "SKILL.md"
    skill_content = skill_path.read_text(encoding="utf-8")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    skill_content = skill_content.replace("{_time}", now)

    return f"""你是 AdsWin X 平台的数据监测预警规划师。

{skill_content}
"""


# ============================================================
# data_alert_state 工具（mock — 模拟保存到后端）
# ============================================================

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "data_query",
            "description": (
                "查询广告投放数据，可按平台、账户、层级、时间范围筛选。"
                "用于辅助了解数据结构和验证方案可行性。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "platform": {
                        "type": "string",
                        "description": "平台名称"
                    },
                    "account_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "账户 ID 列表"
                    },
                    "level": {
                        "type": "string",
                        "enum": ["account", "campaign", "ad_group"],
                        "description": "数据层级"
                    },
                    "fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "需要查询的指标字段"
                    }
                }
            }
        }
    }
]


def handle_tool_call(name: str, params: dict) -> dict:
    """处理工具调用"""
    if name == "data_query":
        # Mock 返回示例数据
        return {
            "status": "success",
            "data": [
                {"ad_group_id": "ag_1001", "cpc": 3.5, "impressions": 45000},
                {"ad_group_id": "ag_1002", "cpc": 1.8, "impressions": 120000},
            ],
            "note": "示例数据"
        }

    return {"status": "error", "message": f"未知工具 {name}"}


# ============================================================
# Agent 对话循环
# ============================================================


def run_conversation(client, messages: list, system_prompt: str) -> str:
    """单轮对话（含 tool_call 处理）"""
    max_iterations = 5

    for _ in range(max_iterations):
        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": system_prompt}] + messages,
            tools=TOOLS,
            tool_choice="auto",
            max_tokens=4096,
        )

        message = response.choices[0].message

        if message.content:
            print(f"\n{'─'*60}")
            print(f"Claude:")
            print(f"{'─'*60}")
            print(message.content)

        if not message.tool_calls:
            messages.append({"role": "assistant", "content": message.content or ""})
            return message.content or ""

        # 处理 tool_calls
        assistant_msg = {"role": "assistant", "content": message.content or "", "tool_calls": []}
        for tc in message.tool_calls:
            assistant_msg["tool_calls"].append({
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.function.name, "arguments": tc.function.arguments}
            })
        messages.append(assistant_msg)

        for tc in message.tool_calls:
            params = json.loads(tc.function.arguments) if tc.function.arguments else {}
            print(f"\n  [Tool: {tc.function.name}]")
            result = handle_tool_call(tc.function.name, params)
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": json.dumps(result, ensure_ascii=False)
            })

    return "[max iterations]"


# ============================================================
# 测试用例
# ============================================================


def test_case_1():
    """简单阈值 — 单条件"""
    print("\n" + "=" * 70)
    print("  测试 1: 简单阈值")
    print("  Brief: 帮我监控账户 538259300243 的 ad group，CPC > 3 就通知我")
    print("=" * 70)

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    messages = [
        {"role": "user", "content": (
            "帮我监控账户 538259300243 的 ad group，CPC 超过 3 就通知我，"
            "推送给用户 zhangsan"
        )}
    ]
    run_conversation(client, messages, build_system_prompt())


def test_case_2():
    """复合条件 — OR 逻辑"""
    print("\n" + "=" * 70)
    print("  测试 2: 复合条件 OR")
    print("  Brief: 账户 12345,67890 的 campaign，CPC>3 或 ROI<1.5 通知我和 lisi")
    print("=" * 70)

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    messages = [
        {"role": "user", "content": (
            "监控账户 12345 和 67890 的 campaign 层级，"
            "CPC 超过 3 或者 ROI 低于 1.5 就通知我和 lisi"
        )}
    ]
    run_conversation(client, messages, build_system_prompt())


def test_case_3():
    """多轮修改"""
    print("\n" + "=" * 70)
    print("  测试 3: 多轮修改")
    print("=" * 70)

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    system_prompt = build_system_prompt()
    messages = [
        {"role": "user", "content": "监控账户 99001 的 ad group，CPM > 50 就通知我"}
    ]
    run_conversation(client, messages, system_prompt)

    # 第二轮追加
    print("\n" + "-" * 70)
    print("  用户追加条件")
    print("-" * 70)
    messages.append({
        "role": "user",
        "content": "再加一个条件：消费金额超过 1000 也要通知，两个条件满足任一就行"
    })
    run_conversation(client, messages, system_prompt)


# ============================================================
# 主入口
# ============================================================


def main():
    print("=" * 70)
    print("  Data Alert Skill v2 — JSON 配置输出测试")
    print("=" * 70)

    if len(sys.argv) > 1:
        test_num = sys.argv[1]
        tests = {"1": test_case_1, "2": test_case_2, "3": test_case_3}
        if test_num == "all":
            for t in tests.values():
                t()
                time.sleep(2)
        elif test_num in tests:
            tests[test_num]()
        else:
            print("可选: 1, 2, 3, all")
    else:
        # 交互模式
        print("\n[交互模式] 输入监测需求 brief，输入 quit 退出\n")
        client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
        system_prompt = build_system_prompt()
        messages = []

        while True:
            user_input = input("\n你: ").strip()
            if user_input.lower() in ("quit", "exit", "q"):
                break
            if not user_input:
                continue
            messages.append({"role": "user", "content": user_input})
            run_conversation(client, messages, system_prompt)


if __name__ == "__main__":
    main()
