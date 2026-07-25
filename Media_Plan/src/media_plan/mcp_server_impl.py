"""
MCP Server 实现 — 媒体计划 Skill 的工具执行逻辑。

工具列表：
- list_skills / activate_skill (Skill 发现与激活)
- query_account_structure (查询账户结构数据)
- query_benchmark (查询行业基准)
- generate_media_plan (分析数据 + 生成媒体计划)

启动方式：
    python -m src.media_plan.mcp_server_impl
"""

import json
import os
import sys
from datetime import datetime
from dateutil.relativedelta import relativedelta

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# === 配置 ===
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(BASE_DIR, "data")
SKILLS_ROOT = os.path.join(BASE_DIR, "agent_skills")

server = Server("media-plan-tools")

# === 全局状态 ===
_active_skills: dict = {}
_active_tools: set = set()


# === 数据加载 ===
def _load_json(filename: str):
    filepath = os.path.join(DATA_DIR, filename)
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


# === Skill 发现 ===
def _scan_skills() -> list:
    """扫描 agent_skills 目录，返回可用 Skill 列表"""
    skills = []
    if not os.path.isdir(SKILLS_ROOT):
        return skills
    for name in os.listdir(SKILLS_ROOT):
        skill_dir = os.path.join(SKILLS_ROOT, name)
        skill_md = os.path.join(skill_dir, "SKILL.md")
        api_json = os.path.join(skill_dir, "api.json")
        if os.path.isfile(skill_md):
            with open(skill_md, "r", encoding="utf-8") as f:
                content = f.read()
            desc = ""
            if content.startswith("---"):
                parts = content.split("---", 2)
                if len(parts) >= 3:
                    for line in parts[1].strip().split("\n"):
                        if line.startswith("description:"):
                            desc = line.split(":", 1)[1].strip()
            tools_list = []
            if os.path.isfile(api_json):
                with open(api_json, "r", encoding="utf-8") as f:
                    tools_list = json.load(f)
            skills.append({
                "name": name,
                "description": desc,
                "tools": tools_list,
                "skill_md_path": skill_md
            })
    return skills


# === 工具定义 ===
@server.list_tools()
async def list_tools():
    """返回所有可用工具"""
    tools = [
        Tool(
            name="list_skills",
            description="列出所有可用的 Skill。返回 Skill 名称、描述和工具列表。",
            inputSchema={"type": "object", "properties": {}, "required": []}
        ),
        Tool(
            name="activate_skill",
            description="激活指定 Skill，加载其工作流程和工具集。",
            inputSchema={
                "type": "object",
                "properties": {
                    "skill_name": {"type": "string", "description": "要激活的 Skill 名称"}
                },
                "required": ["skill_name"]
            }
        ),
        Tool(
            name="query_account_structure",
            description="查询历史账户结构数据。返回指定条件下TOP广告账户的投放分配（各媒体各广告类型的消耗比例和绩效指标）。",
            inputSchema={
                "type": "object",
                "properties": {
                    "country_codes": {"type": "array", "items": {"type": "string"}, "description": "国家代码列表，如 ['US', 'GB']"},
                    "media_list": {"type": "array", "items": {"type": "string"}, "description": "媒体平台列表，如 ['Google', 'TikTok']"},
                    "category": {"type": "string", "description": "行业类目: E-commerce / Game / APP"},
                    "purpose": {"type": "string", "description": "投放目的: performance / branding"}
                },
                "required": ["country_codes", "media_list", "category", "purpose"]
            }
        ),
        Tool(
            name="query_benchmark",
            description="查询行业基准数据。返回指定条件下各媒体各广告类型的行业平均KPI指标。",
            inputSchema={
                "type": "object",
                "properties": {
                    "country_codes": {"type": "array", "items": {"type": "string"}, "description": "国家代码列表"},
                    "media_list": {"type": "array", "items": {"type": "string"}, "description": "媒体平台列表"},
                    "category": {"type": "string", "description": "行业类目"},
                    "kpi_field": {"type": "string", "description": "核心KPI字段: cpc/cpa/cpi/roas/ctr/cpm"}
                },
                "required": ["country_codes", "media_list", "category", "kpi_field"]
            }
        ),
        Tool(
            name="generate_media_plan",
            description="基于账户结构数据和行业基准，生成媒体投放计划。支持自定义阶段、按阶段指定不同KPI、自定义维度拆分。输出结构根据用户指定维度灵活调整。",
            inputSchema={
                "type": "object",
                "properties": {
                    "requirements": {
                        "type": "object",
                        "description": "完整需求JSON",
                        "properties": {
                            "purpose": {"type": "string"},
                            "category": {"type": "string"},
                            "media_list": {"type": "array", "items": {"type": "string"}},
                            "country_codes": {"type": "array", "items": {"type": "string"}},
                            "start_time": {"type": "string", "description": "投放开始时间，格式YYYY-MM-DD或YYYY-MM"},
                            "end_time": {"type": "string", "description": "投放结束时间，格式YYYY-MM-DD或YYYY-MM"},
                            "total_budget": {"type": "number"},
                            "kpi_field": {"type": "string", "description": "全局核心KPI（当未指定kpi_per_phase时使用）"},
                            "kpi_per_phase": {
                                "type": "object",
                                "description": "按阶段指定不同KPI，key为阶段名，value为该阶段的kpi字段",
                                "additionalProperties": {"type": "string"}
                            },
                            "custom_phases": {
                                "type": "array",
                                "description": "用户自定义阶段划分。每项包含name/months/budget_ratio",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "name": {"type": "string"},
                                        "months": {"type": "number"},
                                        "budget_ratio": {"type": "number"}
                                    },
                                    "required": ["name", "months", "budget_ratio"]
                                }
                            },
                            "app_name": {"type": "string", "description": "App名称或ID"},
                            "mmp": {"type": "string", "description": "归因平台: AppsFlyer/Adjust/Singular/Branch/Kochava"},
                            "optimization_goal": {"type": "string", "description": "优化目标: INSTALL/PURCHASE/ROAS/RETENTION/EVENT"},
                            "event_name": {"type": "string", "description": "优化事件名"},
                            "creative_direction": {"type": "string", "description": "素材/创意方向描述"},
                            "ad_account_ids": {"type": "array", "items": {"type": "string"}, "description": "广告账户ID列表"},
                            "custom_dimensions": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "name": {"type": "string"},
                                        "values": {"type": "array", "items": {"type": "string"}},
                                        "split_ratio": {"type": "array", "items": {"type": "number"}}
                                    }
                                },
                                "description": "用户自定义的额外拆分维度"
                            }
                        }
                    },
                    "account_data_summary": {"type": "string", "description": "query_account_structure 返回数据的JSON字符串"},
                    "benchmark_data_summary": {"type": "string", "description": "query_benchmark 返回数据的JSON字符串"}
                },
                "required": ["requirements", "account_data_summary", "benchmark_data_summary"]
            }
        ),
    ]
    return tools


# === 工具处理逻辑 ===

def _handle_list_skills() -> dict:
    skills = _scan_skills()
    return {
        "status": "success",
        "skills": skills,
        "hint": "使用 activate_skill 激活感兴趣的 Skill"
    }


def _handle_activate_skill(args: dict) -> dict:
    global _active_skills, _active_tools
    skill_name = args.get("skill_name", "")
    skills = _scan_skills()

    target = None
    for s in skills:
        if s["name"] == skill_name:
            target = s
            break

    if not target:
        return {"status": "error", "message": f"Skill '{skill_name}' not found. Available: {[s['name'] for s in skills]}"}

    with open(target["skill_md_path"], "r", encoding="utf-8") as f:
        skill_content = f.read()

    _active_skills[skill_name] = target
    _active_tools = set(target.get("tools", []))

    return {
        "status": "success",
        "activated": skill_name,
        "workflow": skill_content,
        "available_tools": target.get("tools", [])
    }


def _handle_query_account_structure(args: dict) -> dict:
    """查询账户结构数据 — 使用真实导出格式"""
    country_codes = [c.upper() for c in args.get("country_codes", [])]
    media_list = [m.lower() for m in args.get("media_list", [])]
    category = args.get("category", "Game")
    purpose = args.get("purpose", "performance")

    # ========== 数据源（生产环境替换为 API 调用）==========
    real_data = _load_json("real_account_structure.json")
    rows = real_data.get("data", [])
    # =======================================================

    # 筛选匹配的数据
    filtered = [r for r in rows
                if r.get("country_code", "").upper() in country_codes
                and r.get("media", "").lower() in media_list]

    if not filtered:
        filtered = rows

    # 按广告类型汇总
    ad_type_summary = {}
    total_spend = sum(r.get("total_spend", 0) for r in filtered)

    for r in filtered:
        ad_type = r.get("ad_type", "Unknown")
        if ad_type not in ad_type_summary:
            ad_type_summary[ad_type] = {
                "ad_type": ad_type,
                "channel_type": r.get("channel_type", ""),
                "total_spend": 0,
                "total_clicks": 0,
                "total_impressions": 0,
                "total_conversions": 0,
                "accounts": []
            }
        ad_type_summary[ad_type]["total_spend"] += r.get("total_spend", 0)
        ad_type_summary[ad_type]["total_clicks"] += r.get("total_clicks", 0)
        ad_type_summary[ad_type]["total_impressions"] += r.get("total_impressions", 0)
        ad_type_summary[ad_type]["total_conversions"] += r.get("total_conversions", 0)
        ad_type_summary[ad_type]["accounts"].append({
            "account_id": r.get("account_id"),
            "account_name": r.get("account_name"),
            "spend": r.get("total_spend", 0),
            "kpi_value": r.get("kpi_value")
        })

    # 计算占比
    for ad_type, info in ad_type_summary.items():
        info["spend_ratio"] = round(info["total_spend"] / total_spend, 4) if total_spend > 0 else 0

    return {
        "status": "success",
        "data": {
            "total_accounts": len(filtered),
            "total_spend": round(total_spend, 4),
            "country_codes": country_codes,
            "media": media_list,
            "ad_type_distribution": list(ad_type_summary.values())
        },
        "query_params": {"country_codes": country_codes, "media_list": media_list, "category": category, "purpose": purpose}
    }


def _handle_query_benchmark(args: dict) -> dict:
    """查询行业基准 — 使用真实导出格式"""
    country_codes = [c.upper() for c in args.get("country_codes", [])]
    media_list = [m.lower() for m in args.get("media_list", [])]
    category = args.get("category", "Game")
    kpi_field = args.get("kpi_field", "cpc")

    # ========== 数据源（生产环境替换为 API 调用）==========
    real_data = _load_json("real_industry_benchmark.json")
    rows = real_data.get("data", [])
    # =======================================================

    # 筛选匹配数据
    filtered = [r for r in rows
                if r.get("country_code", "").upper() in country_codes
                and r.get("media", "").lower() in media_list]

    if not filtered:
        filtered = rows

    # 格式化输出，突出用户关心的KPI
    result = []
    for r in filtered:
        entry = {
            "media": r.get("media"),
            "ad_type": r.get("ad_type"),
            "channel_type": r.get("channel_type"),
            "country_code": r.get("country_code"),
            "account_count": r.get("account_count"),
            "total_spend": r.get("total_spend"),
            "kpi_field": kpi_field,
            f"benchmark_{kpi_field}": r.get(f"benchmark_{kpi_field}"),
            "all_benchmarks": {
                "cpc": r.get("benchmark_cpc"),
                "cpm": r.get("benchmark_cpm"),
                "ctr": r.get("benchmark_ctr"),
                "cpa": r.get("benchmark_cpa"),
                "cpi": r.get("benchmark_cpa"),  # CPI 复用 CPA 数据
                "roas": r.get("benchmark_roas"),
                "cvr": r.get("benchmark_cvr")
            }
        }
        result.append(entry)

    return {
        "status": "success",
        "data": result,
        "query_params": {"country_codes": country_codes, "media_list": media_list, "category": category, "kpi_field": kpi_field},
        "benchmarks_found": len(result)
    }


def _handle_generate_media_plan(args: dict) -> dict:
    """生成媒体计划 — 基于真实数据的预算分配逻辑"""
    requirements = args.get("requirements", {})
    account_data_str = args.get("account_data_summary", "{}")
    benchmark_data_str = args.get("benchmark_data_summary", "{}")

    # 解析数据
    try:
        account_data = json.loads(account_data_str) if isinstance(account_data_str, str) else account_data_str
    except (json.JSONDecodeError, TypeError):
        account_data = {}
    try:
        benchmark_data = json.loads(benchmark_data_str) if isinstance(benchmark_data_str, str) else benchmark_data_str
    except (json.JSONDecodeError, TypeError):
        benchmark_data = {}

    total_budget = requirements.get("total_budget", 100000)
    country_codes = requirements.get("country_codes", ["BR"])
    media_list = requirements.get("media_list", ["google"])
    start_time = requirements.get("start_time", "2026-01")
    end_time = requirements.get("end_time", "2026-03")
    custom_dimensions = requirements.get("custom_dimensions", [])
    kpi_field = requirements.get("kpi_field", "cpc")
    kpi_per_phase = requirements.get("kpi_per_phase", {})
    custom_phases = requirements.get("custom_phases", [])

    # 业务字段
    app_name = requirements.get("app_name")
    mmp = requirements.get("mmp")
    optimization_goal = requirements.get("optimization_goal")
    event_name = requirements.get("event_name")
    creative_direction = requirements.get("creative_direction")
    ad_account_ids = requirements.get("ad_account_ids", [])

    # === 预算分配逻辑 ===

    # 1. 计算投放周期（支持 YYYY-MM-DD 和 YYYY-MM 两种格式）
    def parse_time(t, is_end=False):
        for fmt in ["%Y-%m-%d", "%Y-%m"]:
            try:
                d = datetime.strptime(t, fmt)
                if fmt == "%Y-%m" and is_end:
                    d = d + relativedelta(months=1) - relativedelta(days=1)
                return d
            except ValueError:
                continue
        return None

    start = parse_time(start_time, is_end=False)
    end = parse_time(end_time, is_end=True)
    if start and end:
        total_days = (end - start).days + 1
        total_months = max(1, round(total_days / 30.44))
    else:
        total_months = 3
        start = datetime(2026, 1, 1)
        end = datetime(2026, 3, 31)

    # 2. 国家分配
    country_budgets = {}
    if len(country_codes) == 1:
        country_budgets[country_codes[0]] = total_budget
    else:
        per_country = total_budget / len(country_codes)
        for c in country_codes:
            country_budgets[c] = per_country

    # 3. 阶段划分（优先使用用户自定义阶段）
    if custom_phases:
        phases = [{"name": p["name"], "months": p["months"], "budget_ratio": p["budget_ratio"]} for p in custom_phases]
        # 校验months总和
        defined_months = sum(p["months"] for p in phases)
        if defined_months != total_months:
            ratio_sum = sum(p["months"] for p in phases)
            for p in phases:
                p["months"] = max(1, round(p["months"] / ratio_sum * total_months))
        # 校验budget_ratio归一化
        ratio_sum = sum(p["budget_ratio"] for p in phases)
        if abs(ratio_sum - 1.0) > 0.01:
            for p in phases:
                p["budget_ratio"] = p["budget_ratio"] / ratio_sum
    elif total_months <= 2:
        phases = [{"name": "Full Campaign", "months": total_months, "budget_ratio": 1.0}]
    elif total_months <= 4:
        test_months = 1
        phases = [
            {"name": "Testing Phase", "months": test_months, "budget_ratio": 0.3},
            {"name": "Scaling Phase", "months": total_months - test_months, "budget_ratio": 0.7}
        ]
    else:
        test_months = max(1, total_months // 3)
        scale_months = total_months - test_months
        phases = [
            {"name": "Testing & Accumulation Phase", "months": test_months, "budget_ratio": 0.35},
            {"name": "Full Expansion Phase", "months": scale_months, "budget_ratio": 0.65}
        ]

    # 4. 广告类型分配（基于 benchmark 中的消耗占比）
    ad_type_ratios = {}
    if isinstance(benchmark_data, dict) and "data" in benchmark_data:
        bm_rows = benchmark_data["data"]
    elif isinstance(benchmark_data, list):
        bm_rows = benchmark_data
    else:
        bm_rows = []

    total_benchmark_spend = sum(r.get("total_spend", 0) for r in bm_rows if r.get("total_spend"))
    if total_benchmark_spend > 0:
        for r in bm_rows:
            ad_type = r.get("ad_type", "Unknown")
            spend = r.get("total_spend", 0)
            if spend and spend > 0:
                all_benchmarks = r.get("all_benchmarks", {
                    "cpc": r.get("benchmark_cpc"),
                    "cpm": r.get("benchmark_cpm"),
                    "ctr": r.get("benchmark_ctr"),
                    "cpa": r.get("benchmark_cpa"),
                    "cpi": r.get("benchmark_cpa"),
                    "roas": r.get("benchmark_roas"),
                    "cvr": r.get("benchmark_cvr")
                })
                ad_type_ratios[ad_type] = {
                    "spend_ratio": round(spend / total_benchmark_spend, 4),
                    "total_spend": spend,
                    "all_benchmarks": all_benchmarks,
                    f"benchmark_{kpi_field}": r.get(f"benchmark_{kpi_field}") or all_benchmarks.get(kpi_field)
                }

    if not ad_type_ratios:
        ad_type_ratios = {"Default": {"spend_ratio": 1.0, "total_spend": 0, "all_benchmarks": {}, f"benchmark_{kpi_field}": None}}

    # 5. 自定义维度分配
    custom_splits = {}
    for dim in custom_dimensions:
        name = dim.get("name", "unknown")
        values = dim.get("values", [])
        ratios = dim.get("split_ratio", [])
        if not ratios or len(ratios) != len(values):
            ratios = [round(1.0 / len(values), 3)] * len(values) if values else [1.0]
        custom_splits[name] = dict(zip(values, ratios))

    # === 构建分配结果 ===
    allocations = []
    phase_start_date = start
    for phase in phases:
        try:
            ps = phase_start_date
            pe = ps + relativedelta(months=phase["months"]) - relativedelta(days=1)
            phase_start_str = ps.strftime("%Y-%m-%d")
            phase_end = pe.strftime("%Y-%m-%d")
            phase_start_date = ps + relativedelta(months=phase["months"])
        except Exception:
            phase_start_str = start_time if "-" in start_time else start_time + "-01"
            phase_end = end_time if "-" in end_time else end_time + "-28"
            phase_start_date = end

        for country in country_codes:
            country_total = country_budgets[country]
            phase_budget = round(country_total * phase["budget_ratio"])

            for ad_type, at_info in ad_type_ratios.items():
                at_budget = round(phase_budget * at_info["spend_ratio"])

                # 按阶段取对应KPI的benchmark
                phase_kpi = kpi_per_phase.get(phase["name"], kpi_field)
                all_bm = at_info.get("all_benchmarks", {})
                benchmark_kpi = all_bm.get(phase_kpi) or at_info.get(f"benchmark_{phase_kpi}")

                allocation_entry = {
                    "country": country,
                    "phase": phase["name"],
                    "phase_start": phase_start_str,
                    "phase_end": phase_end,
                    "media": media_list[0] if len(media_list) == 1 else "multi",
                    "ad_type": ad_type,
                    "budget": at_budget,
                    "budget_ratio": at_info["spend_ratio"],
                    "kpi_field": phase_kpi,
                    f"expected_{phase_kpi}": benchmark_kpi
                }

                # 追加自定义维度拆分
                if custom_splits:
                    for dim_name, dim_values in custom_splits.items():
                        for dim_val, dim_ratio in dim_values.items():
                            sub_entry = allocation_entry.copy()
                            sub_entry[dim_name] = dim_val
                            sub_entry["budget"] = round(at_budget * dim_ratio)
                            allocations.append(sub_entry)
                else:
                    allocations.append(allocation_entry)

    # === 构建 benchmark 参考 ===
    benchmark_summary = []
    all_kpi_fields = set([kpi_field] + list(kpi_per_phase.values()))
    for r in bm_rows:
        entry = {
            "ad_type": r.get("ad_type"),
            "account_count": r.get("account_count"),
            "total_spend": r.get("total_spend"),
        }
        all_bm = r.get("all_benchmarks", {
            "cpc": r.get("benchmark_cpc"),
            "cpm": r.get("benchmark_cpm"),
            "ctr": r.get("benchmark_ctr"),
            "cpa": r.get("benchmark_cpa"),
            "cpi": r.get("benchmark_cpa"),
            "roas": r.get("benchmark_roas"),
            "cvr": r.get("benchmark_cvr")
        })
        for kf in all_kpi_fields:
            entry[f"benchmark_{kf}"] = all_bm.get(kf) or r.get(f"benchmark_{kf}")
        entry["all_benchmarks"] = all_bm
        benchmark_summary.append(entry)

    # 维度顺序
    dimensions = ["country", "phase", "ad_type"]
    if len(media_list) > 1:
        dimensions.insert(2, "media")
    for dim in custom_dimensions:
        dimensions.append(dim.get("name", "custom"))

    # KPI描述
    if kpi_per_phase:
        kpi_desc = "各阶段KPI: " + ", ".join([f"{phase}={kpi.upper()}" for phase, kpi in kpi_per_phase.items()])
    else:
        kpi_desc = f"全局KPI: {kpi_field.upper()}"

    # 业务字段提示
    biz_hints = []
    if optimization_goal:
        biz_hints.append(f"优化目标为{optimization_goal}，请在策略中说明各阶段如何配合该目标")
    if event_name:
        biz_hints.append(f"优化事件为'{event_name}'，请在KPI预期中关联该事件的转化预估")
    if mmp:
        biz_hints.append(f"使用{mmp}归因，请在执行建议中注明归因窗口设置建议")
    if creative_direction:
        biz_hints.append(f"素材方向为'{creative_direction}'，请在各阶段策略中融入创意建议")
    if ad_account_ids:
        biz_hints.append(f"指定账户: {ad_account_ids}，请在输出中标注账户分配")
    if app_name:
        biz_hints.append(f"App名称为'{app_name}'，请在方案标题和策略中体现")
    biz_hint_str = "。".join(biz_hints) if biz_hints else ""

    return {
        "status": "success",
        "plan_summary": {
            "total_budget": total_budget,
            "period": f"{start.strftime('%Y-%m-%d')} ~ {end.strftime('%Y-%m-%d')}",
            "total_months": total_months,
            "countries": country_codes,
            "media": media_list,
            "phases_count": len(phases),
            "kpi_field": kpi_field,
            "kpi_per_phase": kpi_per_phase if kpi_per_phase else None,
            "app_name": app_name,
            "mmp": mmp,
            "optimization_goal": optimization_goal,
            "event_name": event_name,
            "creative_direction": creative_direction,
            "ad_account_ids": ad_account_ids if ad_account_ids else None
        },
        "dimensions": dimensions,
        "phases": phases,
        "ad_type_ratios": {k: v["spend_ratio"] for k, v in ad_type_ratios.items()},
        "custom_splits": custom_splits if custom_splits else None,
        "allocations": allocations,
        "benchmark_reference": benchmark_summary,
        "render_hint": f"请按以下维度层级输出 Markdown 表格: {' > '.join(dimensions)}。包含预算金额、占比和预期KPI（基于benchmark数据）。{kpi_desc}。每个阶段的KPI字段和预期值可能不同，请在表格中标注对应阶段的KPI名称和预期值。若有自定义维度 {[d.get('name') for d in custom_dimensions]}，在表格中增加对应列并按比例拆分预算。{biz_hint_str}"
    }


# === 工具调用路由 ===
@server.call_tool()
async def call_tool(name: str, arguments: dict):
    """路由工具调用"""
    try:
        if name == "list_skills":
            result = _handle_list_skills()
        elif name == "activate_skill":
            result = _handle_activate_skill(arguments)
        elif name == "query_account_structure":
            result = _handle_query_account_structure(arguments)
        elif name == "query_benchmark":
            result = _handle_query_benchmark(arguments)
        elif name == "generate_media_plan":
            result = _handle_generate_media_plan(arguments)
        else:
            result = {"status": "error", "message": f"Unknown tool: {name}"}
    except Exception as e:
        result = {"status": "error", "message": str(e)}

    return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]


# === 入口 ===
async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
