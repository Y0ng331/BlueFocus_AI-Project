"""测试脚本 — 通过 API 端点验证完整流程。

使用方法：
1. 启动服务: python main.py
2. 运行测试: python test_flow.py
"""
import httpx
import json
import sys

BASE_URL = "http://localhost:8080"


def test_sync_flow():
    """测试同步接口的基本流程。"""
    print("=" * 60)
    print("测试同步接口")
    print("=" * 60)

    # 第一轮：用户描述需求
    print("\n[1] 发送需求...")
    resp = httpx.post(f"{BASE_URL}/api/run/sync", json={
        "query": "帮我分析一下近7天抖音上美妆品类的爆款视频",
        "user_id": "test_user",
    }, timeout=60)
    data = resp.json()
    print(f"    Session: {data['session_id']}")
    print(f"    Response: {data['content'][:200]}")

    session_id = data["session_id"]

    # 第二轮：确认生成
    print("\n[2] 确认生成...")
    resp = httpx.post(f"{BASE_URL}/api/run/sync", json={
        "session_id": session_id,
        "query": "确认，请生成报告",
        "user_id": "test_user",
    }, timeout=120)
    data = resp.json()
    print(f"    Response: {data['content'][:300]}")

    # 第三轮：修改请求
    print("\n[3] 请求修改...")
    resp = httpx.post(f"{BASE_URL}/api/run/sync", json={
        "session_id": session_id,
        "query": "结论部分太简单了，请加入具体数据支撑",
        "user_id": "test_user",
    }, timeout=120)
    data = resp.json()
    print(f"    Response: {data['content'][:300]}")

    print("\n" + "=" * 60)
    print("测试完成!")


def test_stream_flow():
    """测试 SSE 流式接口。"""
    print("=" * 60)
    print("测试 SSE 流式接口")
    print("=" * 60)

    with httpx.stream(
        "POST",
        f"{BASE_URL}/api/run/stream",
        json={"query": "帮我分析近30天游戏品类的爆款素材", "user_id": "test_user"},
        timeout=120,
    ) as response:
        for line in response.iter_lines():
            if line.startswith("data:"):
                data = json.loads(line[5:].strip())
                event_type = data.get("type", "")
                if event_type == "text":
                    print(f"  [text] {data['content'][:100]}")
                elif event_type == "tool_call":
                    print(f"  [tool] {data['name']}({json.dumps(data.get('args', {}), ensure_ascii=False)[:80]})")
                elif event_type == "turn_complete":
                    print("  [done]")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "stream":
        test_stream_flow()
    else:
        test_sync_flow()