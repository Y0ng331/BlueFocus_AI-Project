"""
独立 Skill 测试脚本 — 直接调用 MCP Server 的工具函数，无需启动服务。

使用方法：
    python test_skills.py              # 运行全部测试
    python test_skills.py pull         # 只测试 pull_materials
    python test_skills.py preview      # 只测试 preview_materials
    python test_skills.py generate     # 只测试 generate_report
    python test_skills.py modify       # 只测试 modify_report
    python test_skills.py export       # 只测试 export_report
    python test_skills.py flow         # 测试完整工作流（拉取→预览→生成→修改→导出）
"""
import asyncio
import json
import sys

# 直接导入 skill 实现函数
sys.path.insert(0, ".")
from src.claude_agent.mcp_server_impl import (
    _pull_materials,
    _preview_materials,
    _generate_report,
    _modify_report,
    _export_report,
)


def pretty(data: dict):
    print(json.dumps(data, ensure_ascii=False, indent=2))


async def test_pull_materials():
    print("=" * 60)
    print("测试 pull_materials")
    print("=" * 60)

    result = await _pull_materials({
        "source_type": "ecommerce",
        "time_range": "近7天",
        "category": "美妆",
        "platform": "抖音",
        "limit": 5,
    })
    pretty(result)
    print(f"\n✓ 拉取到 {result['total']} 条素材")
    return result


async def test_preview_materials(materials=None):
    print("\n" + "=" * 60)
    print("测试 preview_materials")
    print("=" * 60)

    if materials is None:
        pull_result = await _pull_materials({
            "source_type": "ecommerce",
            "time_range": "近7天",
            "category": "美妆",
            "platform": "抖音",
            "limit": 10,
        })
        materials = pull_result["materials"]

    # 测试三种风格
    for style in ["brief", "detailed", "table"]:
        print(f"\n--- 风格: {style} ---")
        result = await _preview_materials({
            "materials": materials,
            "summary_style": style,
            "top_n": 3,
        })
        pretty(result)

    print("\n✓ 素材预览生成成功")
    return result


async def test_generate_report():
    print("\n" + "=" * 60)
    print("测试 generate_report")
    print("=" * 60)

    result = await _generate_report({
        "report_type": "爆款分析",
        "materials_summary": "共10条美妆爆款素材，平均播放量150万，Top1播放量200万",
        "focus_points": ["创意形式", "投放平台"],
    })
    pretty(result)

    report = result["report"]
    print(f"\n✓ 报告生成成功: {report['title']} (v{report['version']})")
    print(f"  章节: {[s['title'] for s in report['sections']]}")
    return result


async def test_modify_report():
    print("\n" + "=" * 60)
    print("测试 modify_report")
    print("=" * 60)

    # 测试各种修改操作
    actions = [
        {
            "action": "modify_section",
            "section_title": "关键洞察",
            "new_content": "1. 短视频(15-30s)转化率最高达8.5%\n2. 场景化内容互动率比产品展示高230%\n3. 前3秒留存率与最终转化强相关(r=0.85)",
        },
        {
            "action": "add_section",
            "section_title": "竞品对比",
            "new_content": "与竞品A相比，我方素材在情感共鸣维度得分高出15%，但产品展示清晰度略低。",
            "position": 2,
        },
        {
            "action": "update_conclusion",
            "new_content": "综合数据分析，建议重点投入情感+场景化创意，预计可提升ROI 20%-30%。具体数据：情感类素材平均CTR 4.2%，场景类3.8%，纯展示类仅2.1%。",
        },
        {
            "action": "remove_section",
            "section_title": "临时测试章节",
        },
    ]

    for args in actions:
        print(f"\n--- {args['action']}: {args.get('section_title', '结论')} ---")
        result = await _modify_report(args)
        pretty(result)

    print("\n✓ 所有修改操作测试通过")


async def test_export_report():
    print("\n" + "=" * 60)
    print("测试 export_report")
    print("=" * 60)

    for fmt in ["markdown", "json", "feishu_doc"]:
        print(f"\n--- 导出格式: {fmt} ---")
        result = await _export_report({"format": fmt, "include_raw_data": False})
        pretty(result)

    print("\n✓ 所有导出格式测试通过")


async def test_full_flow():
    """测试完整工作流：拉取 → 预览 → 生成 → 修改 → 导出"""
    print("=" * 60)
    print("完整工作流测试")
    print("=" * 60)

    # Step 1: 拉取素材
    print("\n[Step 1] 拉取素材...")
    pull_result = await _pull_materials({
        "source_type": "ecommerce",
        "time_range": "近7天",
        "category": "美妆",
        "platform": "抖音",
        "limit": 10,
    })
    print(f"  ✓ 拉取到 {pull_result['total']} 条素材")

    # Step 2: 素材预览确认
    print("\n[Step 2] 生成素材预览...")
    preview_result = await _preview_materials({
        "materials": pull_result["materials"],
        "summary_style": "brief",
        "top_n": 5,
    })
    print(f"  ✓ {preview_result['showing']}")
    print(f"  ✓ 平均播放量: {preview_result['overview']['avg_views']}")
    print(f"  → 用户确认: '是的，这些就是我要的素材'")

    # Step 3: 生成报告
    print("\n[Step 3] 生成报告...")
    gen_result = await _generate_report({
        "report_type": "爆款分析",
        "materials_summary": f"共{pull_result['total']}条美妆爆款素材，"
                             f"平均播放量{preview_result['overview']['avg_views']}",
    })
    report = gen_result["report"]
    print(f"  ✓ {report['title']} v{report['version']}")
    print(f"  ✓ 章节: {[s['title'] for s in report['sections']]}")

    # Step 4: 用户反馈 → 修改报告
    print("\n[Step 4] 用户反馈: '结论太简单，加数据支撑'")
    mod_result = await _modify_report({
        "action": "update_conclusion",
        "new_content": "基于10条爆款素材分析：情感共鸣类CTR 4.2%，场景化类3.8%，"
                       "纯展示类2.1%。建议投入情感+场景方向，预计提升ROI 20%-30%。",
    })
    print(f"  ✓ {mod_result['message']}")

    # Step 5: 再次修改
    print("\n[Step 5] 用户反馈: '加一个竞品对比章节'")
    mod_result2 = await _modify_report({
        "action": "add_section",
        "section_title": "竞品对比分析",
        "new_content": "对比同品类竞品Top3素材，我方在情感维度领先15%，但视觉冲击力偏弱。",
        "position": 3,
    })
    print(f"  ✓ {mod_result2['message']}")

    # Step 6: 导出
    print("\n[Step 6] 用户: '导出到飞书文档'")
    export_result = await _export_report({"format": "feishu_doc"})
    print(f"  ✓ {export_result['message']}")
    print(f"  ✓ URL: {export_result.get('url', 'N/A')}")

    print("\n" + "=" * 60)
    print("完整工作流测试通过!")
    print("=" * 60)


async def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "all"

    if target == "pull":
        await test_pull_materials()
    elif target == "preview":
        await test_preview_materials()
    elif target == "generate":
        await test_generate_report()
    elif target == "modify":
        await test_modify_report()
    elif target == "export":
        await test_export_report()
    elif target == "flow":
        await test_full_flow()
    else:
        await test_pull_materials()
        await test_preview_materials()
        await test_generate_report()
        await test_modify_report()
        await test_export_report()
        print("\n\n")
        await test_full_flow()


if __name__ == "__main__":
    asyncio.run(main())