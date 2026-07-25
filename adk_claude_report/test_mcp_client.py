"""
MCP Server 测试客户端 — 通过 stdio 协议连接 mcp_server_impl.py 并调用工具。

用法：python test_mcp_client.py
"""
import asyncio
import json
import sys
import os

# Windows 编码修复
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    # MCP Server 脚本路径
    server_script = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "src", "claude_agent", "mcp_server_impl.py",
    )

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[server_script],
    )

    print("=" * 60)
    print("MCP Server 测试客户端")
    print("=" * 60)

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            # 初始化
            await session.initialize()
            print("\n✅ MCP Server 连接成功\n")

            # 1. 列出所有工具
            tools = await session.list_tools()
            print(f"📋 注册工具数量: {len(tools.tools)}")
            for t in tools.tools:
                print(f"   - {t.name}: {t.description[:50]}...")
            print()

            # 2. 测试 pull_materials（筛选 tiktok 平台）
            print("-" * 60)
            print("🧪 测试 pull_materials(platform='tiktok', limit=5)")
            print("-" * 60)
            result = await session.call_tool("pull_materials", {
                "platform": "tiktok",
                "limit": 5,
            })
            data = json.loads(result.content[0].text)
            print(f"   状态: {data['status']}")
            print(f"   总数: {data['total']}")
            print(f"   筛选条件: {data.get('filters_applied', {})}")
            if data.get("materials"):
                print(f"   前2条素材:")
                for m in data["materials"][:2]:
                    print(f"     - [{m['platform']}] {m['title'][:40]} | 曝光:{m['impression']}")
            print()

            # 3. 测试 pull_materials（筛选巴西）
            print("-" * 60)
            print("🧪 测试 pull_materials(country='巴西', limit=5)")
            print("-" * 60)
            result = await session.call_tool("pull_materials", {
                "country": "巴西",
                "limit": 5,
            })
            data = json.loads(result.content[0].text)
            print(f"   状态: {data['status']}")
            print(f"   总数: {data['total']}")
            if data.get("materials"):
                for m in data["materials"][:3]:
                    print(f"     - {m['title'][:40]} | 曝光:{m['impression']} | 国家:{m['countries']}")
            print()

            # 4. 测试 preview_materials（从缓存读取）
            print("-" * 60)
            print("🧪 测试 preview_materials(top_n=3)")
            print("-" * 60)
            result = await session.call_tool("preview_materials", {
                "top_n": 3,
                "summary_style": "brief",
            })
            data = json.loads(result.content[0].text)
            print(f"   状态: {data['status']}")
            if data["status"] == "success":
                print(f"   概览: 共{data['overview']['total_count']}条, 平均曝光:{data['overview']['avg_impression']}")
                print(f"   展示: {data['showing']}")
            else:
                print(f"   消息: {data.get('message')}")
            print()

            # 5. 测试 analyze_materials（分析1条，验证 Gemini 调用）
            print("-" * 60)
            print("🧪 测试 analyze_materials(top_n=1) — 调用 Gemini 视觉分析")
            print("-" * 60)
            result = await session.call_tool("analyze_materials", {
                "top_n": 1,
            })
            data = json.loads(result.content[0].text)
            print(f"   状态: {data['status']}")
            print(f"   分析方法: {data.get('analysis_method')}")
            print(f"   成功: {data['summary']['total_analyzed']}条, 失败: {data['summary']['total_failed']}条")
            if data.get("materials_analysis"):
                analysis = data["materials_analysis"][0]
                meta = analysis.get("_metadata", {})
                print(f"   素材: {meta.get('title', '')[:40]}")
                print(f"   类型: {meta.get('media_type')}")
                attrs = analysis.get("Video Attributes", {})
                if attrs.get("Keywords"):
                    print(f"   关键词: {attrs['Keywords'][:5]}")
                if attrs.get("Video Type"):
                    print(f"   视频类型: {attrs['Video Type']}")
            print()

            print("=" * 60)
            print("✅ MCP Server 测试完成")
            print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
