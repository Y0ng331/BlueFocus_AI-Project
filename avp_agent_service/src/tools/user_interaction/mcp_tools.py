"""
用户交互 MCP Tools — 通用表单交互

设计见 DESIGN.md。Tool 调用后立即返回，不阻塞。
前端通过 SSE 事件流中的 function_call 识别交互类型并渲染 UI，
用户操作后通过正常 chat 提交响应，Agent 下一轮处理。

集成方式：在 blue_api_mcp_server.py 的 create_blue_api_mcp_server() 中
调用 create_interaction_tools(ctx_ref) 获取 tool 列表，合并到 all_tools。
"""
import json
import logging
import re
from typing import Annotated, Any, NotRequired, TypedDict

from claude_agent_sdk import tool as sdk_tool

logger = logging.getLogger("avp_agent_service")


# ── 结构定义 ──────────────────────────────────────────────────────────────

class MediaValue(TypedDict):
    """多媒体资源值（公网可访问）。"""
    url: str             # 公网可访问的资源地址
    name: str            # 资源显示名称（如 "封面图.jpg"）
    media_type: str      # "image" / "video" / "audio" / "other"


class FieldOption(TypedDict):
    """select / multi_select 的选项。"""
    label: str
    value: str


class FormField(TypedDict):
    """表单字段定义。"""
    key: str                                    # 字段唯一标识（同一 tab 内唯一）
    type: str                                   # 字段类型，见 VALID_FIELD_TYPES
    label: NotRequired[str]                     # 显示标签（info 类型可省略）
    value: NotRequired[Any]                     # 默认值（media_info 时为 MediaValue）
    required: NotRequired[bool]                 # 是否必填，默认 false
    description: NotRequired[str]               # 字段说明
    # text / textarea
    placeholder: NotRequired[str]
    rows: NotRequired[int]                      # textarea 行数
    # number
    min: NotRequired[float]
    max: NotRequired[float]
    step: NotRequired[float]
    # range
    min_limit: NotRequired[float]
    max_limit: NotRequired[float]
    # select / multi_select（必须提供）
    options: NotRequired[list[FieldOption]]
    # info（必须提供，markdown）
    content: NotRequired[str]
    # media_info
    accept: NotRequired[list[str]]              # 允许的 media_type，如 ["image", "video"]
    preview: NotRequired[bool]                  # 前端是否展示预览，默认 true


class FormTab(TypedDict):
    """Tab 页签定义。"""
    key: str                                    # tab 唯一标识（全局唯一）
    label: str                                  # tab 标签文字
    description: NotRequired[str]               # tab 说明
    fields: list[FormField]                     # 表单字段列表（1-12 个）


# ── 约束常量 ──────────────────────────────────────────────────────────────

VALID_FIELD_TYPES = frozenset({
    "text", "textarea", "number", "range",
    "select", "multi_select", "checkbox",
    "info", "media_info",
})

VALID_MODES = frozenset({"form", "preview"})
VALID_MEDIA_TYPES = frozenset({"image", "video", "audio", "other"})

MAX_TABS = 5
MAX_FIELDS_PER_TAB = 12

# 需要 options 的类型
_TYPES_REQUIRE_OPTIONS = frozenset({"select", "multi_select"})

# ── 各字段类型的正确示例 + 常见错误（错误时按需附带） ────────────────────────

_TYPE_EXAMPLES: dict[str, str] = {
    "text": '✓ {"key":"title","type":"text","label":"标题","required":true}',
    "textarea": '✓ {"key":"desc","type":"textarea","label":"描述","rows":4}',
    "number": '✓ {"key":"count","type":"number","label":"数量","value":3,"min":1,"max":10}',
    "range": '✓ {"key":"dur","type":"range","label":"时长(秒)","min_limit":10,"max_limit":120,"value":{"min":30,"max":60}}\n'
             '✗ 错误: value 用 min_limit/max_limit 或不是对象 → 边界用 min_limit/max_limit，值用 value:{"min","max"}',
    "select": '✓ {"key":"style","type":"select","label":"风格","options":[{"label":"电影感","value":"cinematic"}]}\n'
              '✗ 错误: 缺少 options → select/multi_select 必须提供 options:[{label,value}]',
    "multi_select": '✓ {"key":"tags","type":"multi_select","label":"标签","options":[{"label":"搞笑","value":"funny"}]}',
    "checkbox": '✓ {"key":"enabled","type":"checkbox","label":"启用","value":true}',
    "info": '✓ {"key":"tip","type":"info","content":"提交后开始处理"}\n'
            '✗ 错误: 用 label 代替 content → info 必须用 content (markdown)，不需要 label',
    "media_info": '✓ {"key":"cover","type":"media_info","label":"封面","accept":["image"],"value":{"url":"https://cdn.example.com/a.jpg","name":"封面.jpg","media_type":"image"}}\n'
                  '✗ 错误: value 传 URL 字符串 → value 必须是对象 {url, name, media_type}',
}

# field 通用规则（缺 key / 未知 type 时附带）
_FIELD_COMMON_HINT = "每个 field 必须有 key（字符串）和 type（text/textarea/number/range/select/multi_select/checkbox/info/media_info）"


# ── 工具工厂 ──────────────────────────────────────────────────────────────

def create_interaction_tools(ctx_ref: list, tracker=None):
    """创建交互类 MCP tool 列表，供 blue_api_mcp_server 集成。

    Args:
        ctx_ref: 闭包引用 [CCToolCallCtx | None]，与 blue_api_mcp_server 共享。
        tracker: BlueApiCallTracker 实例，用于 per-turn 交互次数限制。
    """

    def _inject_context(context: dict) -> dict:
        """从 ctx 自动注入缺失的上下文字段。"""
        ctx = ctx_ref[0] if ctx_ref else None
        if not ctx:
            return context

        inject_map = {
            "project_id": ctx.project_id,
            "user_uid": ctx.user_uid,
        }
        for key, val in inject_map.items():
            if val is not None and key not in context:
                context[key] = val
        return context

    # ── ask_user_interact: 通用多 Tab 表单交互 ──────────────────────────────

    @sdk_tool(
        name="ask_user_interact",
        description=(
            "向用户推送交互表单或预览内容，由前端渲染 UI。\n\n"
            "**mode 参数**：\n"
            "- `form`（默认）：表单模式，用户填写后提交。调用后必须立即结束本轮，"
            "每轮仅允许提交一次，重复调用会被拒绝。\n"
            "- `preview`：预览模式，纯展示（如生成结果的图片/视频），无确认/取消按钮，"
            "调用后可继续输出文字或调用其他工具，不受 per-turn 次数限制。\n\n"
            "**约束**：最多 5 个 tab，每个 tab 最多 12 个 field。\n"
            "tab.key 全局唯一，field.key 在同一 tab 内唯一。\n\n"
            "**字段类型（9 种）**：\n"
            "text, textarea, number, range, select, multi_select, checkbox, info, media_info\n\n"
            "**类型要点**：\n"
            "- select/multi_select 必须提供 options: [{label, value}]\n"
            "- info 必须提供 content (markdown)，无需 label\n"
            "- range 的边界用 min_limit/max_limit，值用 value:{min,max}\n"
            "- media_info 的 value: {url, name, media_type}，media_type 支持 image/video/audio/other（other 用于 txt、json 等 CDN 资源），可设 accept 限制类型\n\n"
            "**最小示例**：\n"
            '{"interaction_type":"config","title":"配置确认",'
            '"tabs":[{"key":"main","label":"设置","fields":['
            '{"key":"name","type":"text","label":"名称","required":true},'
            '{"key":"style","type":"select","label":"风格",'
            '"options":[{"label":"电影感","value":"cinematic"}]},'
            '{"key":"cover","type":"media_info","label":"封面",'
            '"value":{"url":"https://cdn.example.com/a.jpg","name":"封面.jpg","media_type":"image"}},'
            '{"key":"tip","type":"info","content":"提交后开始处理"}'
            ']}],"context":{}}\n\n'
            "**context**：project_id 等由系统自动注入，无需手动传入。"
        ),
        input_schema={
            "interaction_type": Annotated[str, "交互类型标识（英文 snake_case），前端据此渲染对应 UI"],
            "title": Annotated[str, "标题，简洁描述本次交互目的"],
            "tabs": Annotated[list[dict], (
                "Tab 页签列表（1-5 个）。\n"
                "select/multi_select 必须提供 options: [{label, value}]。\n"
                "info 类型必须提供 content (markdown)。\n"
                "media_info 的 value 为 {url, name, media_type} 对象。\n"
                "单 tab 时前端自动隐藏 tab 栏。"
            )],
            "mode": Annotated[str, "form（默认）= 表单模式，需用户确认提交；preview = 预览模式，纯展示无按钮"],
            "context": Annotated[dict, "可选上下文参数。project_id 等由系统自动注入，通常留空 {}"],
        },
    )
    async def ask_user_interact_tool(args):
        interaction_type = args.get("interaction_type", "unknown")
        title = args.get("title", "")
        tabs = args.get("tabs", [])
        mode = args.get("mode", "form")
        context = args.get("context") or {}

        # mode 校验
        if mode not in VALID_MODES:
            mode = "form"

        is_form = mode == "form"

        # per-turn 交互次数限制：仅 form 模式受限
        if is_form and tracker is not None and tracker._turn_interaction_count >= 1:
            logger.warning(f"[ask_user_interact] 本轮已提交过交互表单，拒绝重复提交")
            return _err(
                "本轮对话已提交过一次用户交互表单，不允许重复提交。"
                "请在下一轮对话中再次发起交互请求。"
            )

        # 校验 tabs 结构
        err = _validate_tabs(tabs)
        if err:
            logger.warning(f"[ask_user_interact] 校验失败: {err}")
            hints = _build_error_hints(tabs)
            detail = f"涉及字段的正确示例:\n{hints}" if hints else ""
            return _err_detail(f"表单校验失败:\n{err}", detail)

        # 自动注入上下文
        context = _inject_context(context)

        # 记录本轮交互计数（仅 form 模式）
        if is_form and tracker is not None:
            tracker._turn_interaction_count += 1

        logger.info(
            f"[ask_user_interact] mode={mode} type={interaction_type} title={title} "
            f"tabs={len(tabs)} context_keys={list(context.keys())}"
        )

        if is_form:
            message = (
                "交互表单已推送给用户，请等待用户在前端确认后继续。"
                "本轮到此结束，不要输出任何额外文字或调用其他工具。"
            )
        else:
            message = "预览内容已推送给用户。可以继续输出文字或调用其他工具。"

        return _ok({
            "status": "success",
            "message": message,
        })

    return [ask_user_interact_tool]


# ── 校验 ──────────────────────────────────────────────────────────────────

# 去除路径前缀和 key 标识后用于去重的正则
_RE_DEDUP_STRIP = re.compile(
    r"tabs\[\d+\](?:\.fields\[\d+\])?(?:\.\w+\[\d+\])?\s*"  # 路径前缀
    r"|(?:\(key=\S+?\)\s*)"                                    # (key=xxx)
)


def _build_error_hints(tabs: list) -> str:
    """从 tabs 中收集出现的字段类型，返回对应的正确示例。"""
    types_seen: set[str] = set()
    has_field_structure_error = False
    for tab in tabs:
        if not isinstance(tab, dict):
            continue
        for field in tab.get("fields", []):
            if not isinstance(field, dict):
                has_field_structure_error = True
                continue
            ftype = field.get("type")
            if ftype and ftype in _TYPE_EXAMPLES:
                types_seen.add(ftype)
            if not field.get("key") or not ftype:
                has_field_structure_error = True

    lines: list[str] = []
    if has_field_structure_error:
        lines.append(f"通用: {_FIELD_COMMON_HINT}")
    for t in sorted(types_seen):
        lines.append(f"{t}: {_TYPE_EXAMPLES[t]}")
    return "\n".join(lines)


def _dedup_errors(errors: list[str]) -> list[str]:
    """同类错误去重：按错误模板分组，保留首条 + 额外计数。"""
    seen: dict[str, list[str]] = {}  # template → [full_errors]
    order: list[str] = []            # 保持首次出现顺序
    for err in errors:
        template = _RE_DEDUP_STRIP.sub("", err).strip()
        if template not in seen:
            seen[template] = []
            order.append(template)
        seen[template].append(err)

    result: list[str] = []
    for tpl in order:
        items = seen[tpl]
        result.append(items[0])
        if len(items) > 1:
            result.append(f"  ↳ 另有 {len(items) - 1} 处同类问题")
    return result

def _validate_tabs(tabs: list) -> str | None:
    """校验 tabs 结构，收集所有错误后一次性返回。"""
    if not tabs or not isinstance(tabs, list):
        return "tabs 不能为空且必须是列表"
    if len(tabs) > MAX_TABS:
        return f"tabs 数量不能超过 {MAX_TABS}，当前 {len(tabs)}"

    errors: list[str] = []
    seen_tab_keys: set[str] = set()
    for i, tab in enumerate(tabs):
        if not isinstance(tab, dict):
            errors.append(f"tabs[{i}] 必须是字典")
            continue
        tab_key = tab.get("key")
        if not tab_key or not isinstance(tab_key, str):
            errors.append(f"tabs[{i}] 缺少 key 或 key 不是字符串")
            continue
        if tab_key in seen_tab_keys:
            errors.append(f"tabs[{i}] key='{tab_key}' 重复")
        seen_tab_keys.add(tab_key)
        if not tab.get("label"):
            errors.append(f"tabs[{i}] 缺少 label")

        fields = tab.get("fields")
        if not fields or not isinstance(fields, list):
            errors.append(f"tabs[{i}] (key={tab_key}) 的 fields 不能为空")
            continue
        if len(fields) > MAX_FIELDS_PER_TAB:
            errors.append(
                f"tabs[{i}] (key={tab_key}) fields 数量不能超过 "
                f"{MAX_FIELDS_PER_TAB}，当前 {len(fields)}"
            )

        seen_field_keys: set[str] = set()
        for j, field in enumerate(fields):
            errs = _validate_field(field, i, j, tab_key, seen_field_keys)
            errors.extend(errs)

    return "\n".join(_dedup_errors(errors)) if errors else None


def _normalize_field_value(field: dict, ftype: str):
    """尝试自动修正常见的 value 类型错误，就地修改 field。"""
    value = field.get("value")
    if value is None:
        return

    if ftype == "checkbox" and isinstance(value, str):
        # "true"/"false" → bool
        field["value"] = value.lower() in ("true", "1", "yes")

    elif ftype == "number" and isinstance(value, str):
        # "30" → 30
        try:
            field["value"] = float(value) if "." in value else int(value)
        except (ValueError, TypeError):
            pass

    elif ftype == "multi_select" and isinstance(value, str):
        # "cinematic" → ["cinematic"]
        field["value"] = [value]

    elif ftype == "range":
        # 平铺 {"min": 30, "max": 60} 在 field 层级 → 修正为 value 对象
        if not isinstance(value, dict):
            # value 不是 dict，尝试从 field 的 min/max 构造
            fmin = field.get("min")
            fmax = field.get("max")
            if fmin is not None and fmax is not None:
                field["value"] = {"min": fmin, "max": fmax}
        else:
            # value 是 dict 但用了 min_limit/max_limit 命名
            if "min_limit" in value and "min" not in value:
                value["min"] = value.pop("min_limit")
            if "max_limit" in value and "max" not in value:
                value["max"] = value.pop("max_limit")

    elif ftype == "media_info":
        if isinstance(value, str):
            # 纯 URL 字符串 → 尝试构造 MediaValue 对象
            if value.startswith(("http://", "https://")):
                name = value.rsplit("/", 1)[-1].split("?")[0] or "media"
                ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
                field["value"] = {"url": value, "name": name, "media_type": _guess_media_type(ext)}
        elif isinstance(value, dict) and value.get("url"):
            # dict 但缺 name / media_type → 自动补全
            url = value["url"]
            if not value.get("name"):
                value["name"] = url.rsplit("/", 1)[-1].split("?")[0] or "素材"
            if not value.get("media_type") or value["media_type"] not in VALID_MEDIA_TYPES:
                ext = url.rsplit(".", 1)[-1].lower().split("?")[0] if "." in url else ""
                value["media_type"] = _guess_media_type(ext)


def _guess_media_type(ext: str) -> str:
    """根据文件扩展名猜测 media_type。"""
    _IMAGE_EXTS = {"jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "ico"}
    _VIDEO_EXTS = {"mp4", "mov", "avi", "mkv", "webm", "flv", "wmv"}
    _AUDIO_EXTS = {"mp3", "wav", "aac", "ogg", "flac", "m4a", "wma"}
    if ext in _IMAGE_EXTS:
        return "image"
    if ext in _VIDEO_EXTS:
        return "video"
    if ext in _AUDIO_EXTS:
        return "audio"
    return "other"  # 非图片/视频/音频的 CDN 资源（txt, json 等）


def _validate_field(
    field: dict, tab_idx: int, field_idx: int,
    tab_key: str, seen_field_keys: set[str],
) -> list[str]:
    """校验单个 field，返回所有错误列表。"""
    prefix = f"tabs[{tab_idx}].fields[{field_idx}]"
    errors: list[str] = []

    if not isinstance(field, dict):
        return [f"{prefix} 必须是字典"]

    field_key = field.get("key")
    if not field_key or not isinstance(field_key, str):
        errors.append(f"{prefix} 缺少 key 或 key 不是字符串")
        field_key = f"?{field_idx}"  # 占位，继续校验其他字段
    else:
        if field_key in seen_field_keys:
            errors.append(f"{prefix} key='{field_key}' 在 tab '{tab_key}' 内重复")
        seen_field_keys.add(field_key)

    ftype = field.get("type")
    if not ftype:
        errors.append(f"{prefix} (key={field_key}) 缺少 type")
        return errors  # 无 type 无法继续校验类型相关规则
    if ftype not in VALID_FIELD_TYPES:
        errors.append(
            f"{prefix} (key={field_key}) type='{ftype}' 不合法，"
            f"支持: {', '.join(sorted(VALID_FIELD_TYPES))}"
        )
        return errors

    # 自动修正常见 value 类型错误（程序化兜底）
    _normalize_field_value(field, ftype)

    if not field.get("label") and ftype != "info":
        errors.append(f"{prefix} (key={field_key}) 非 info 类型必须提供 label")

    # select / multi_select 必须有 options
    if ftype in _TYPES_REQUIRE_OPTIONS:
        opts = field.get("options")
        if not opts or not isinstance(opts, list):
            errors.append(f"{prefix} (key={field_key}) type='{ftype}' 必须提供 options 列表")
        else:
            for k, opt in enumerate(opts):
                if not isinstance(opt, dict) or "label" not in opt or "value" not in opt:
                    errors.append(f"{prefix}.options[{k}] 必须包含 label 和 value")

    # info 必须有 content
    if ftype == "info" and not field.get("content"):
        errors.append(f"{prefix} (key={field_key}) type='info' 必须提供 content")

    # media_info value 校验
    if ftype == "media_info":
        value = field.get("value")
        if value is not None:
            errors.extend(_validate_media_value(value, prefix, field_key))
        # accept 校验：字符串自动转列表
        accept = field.get("accept")
        if accept is not None:
            if isinstance(accept, str):
                field["accept"] = [accept]
                accept = field["accept"]
            if not isinstance(accept, list) or not all(isinstance(a, str) for a in accept):
                errors.append(f"{prefix} (key={field_key}) accept 必须是字符串列表")
            else:
                invalid = set(accept) - VALID_MEDIA_TYPES
                if invalid:
                    errors.append(
                        f"{prefix} (key={field_key}) accept 包含无效类型 {invalid}，"
                        f"支持: {', '.join(sorted(VALID_MEDIA_TYPES))}"
                    )

    return errors


def _validate_media_value(value: Any, prefix: str, field_key: str) -> list[str]:
    """校验 media_info 字段的 value 结构，返回所有错误列表。"""
    if not isinstance(value, dict):
        return [f"{prefix} (key={field_key}) value 必须是对象 {{url, name, media_type}}"]
    errors: list[str] = []
    url = value.get("url")
    if not url or not isinstance(url, str):
        errors.append(f"{prefix} (key={field_key}) value 缺少 url")
    elif not url.startswith(("http://", "https://")):
        errors.append(f"{prefix} (key={field_key}) url 必须以 http(s):// 开头")
    return errors


# ── 工具返回格式 ──────────────────────────────────────────────────────────

def _ok(data):
    text = json.dumps(data, ensure_ascii=False) if not isinstance(data, str) else data
    return {"content": [{"type": "text", "text": text}]}


def _err(message: str):
    """返回带 is_error 标记的 tool result，SDK 会设置 CallToolResult(isError=True)。"""
    return {"content": [{"type": "text", "text": message}], "is_error": True}


def _err_detail(error: str, detail: str = ""):
    """返回结构化错误：error 给前端展示，detail 给 AI 参考（如 few-shot）。

    前端 extract_error_message 优先取 error 字段（短消息），
    AI 通过 ToolResultBlock.content 看到完整 JSON（含 detail）。
    """
    data: dict = {"error": error}
    if detail:
        data["detail"] = detail
    text = json.dumps(data, ensure_ascii=False)
    return {"content": [{"type": "text", "text": text}], "is_error": True}
