"""
异步任务轮询 — 完成条件评估器。

支持的条件格式:
  单条件: {"field": "data.state", "op": "eq", "value": "success"}
  OR 组合: {"any_of": [条件1, 条件2, ...]}
  AND 组合: {"all_of": [条件1, 条件2, ...]}

支持的操作符: eq, ne, in, not_in, exists, contains
"""
from typing import Any

_MISSING = object()


def resolve_path(obj: Any, path: str) -> Any:
    """按 dot-notation 路径取值，如 'data.state' → obj['data']['state']。

    支持数字索引：'data.items.0.name'。
    路径中任何一步缺失返回 _MISSING。
    """
    current = obj
    for part in path.split("."):
        if current is _MISSING or current is None:
            return _MISSING
        if isinstance(current, dict):
            current = current.get(part, _MISSING)
        elif isinstance(current, (list, tuple)):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return _MISSING
        else:
            return _MISSING
    return current


def _apply_op(field_value: Any, op: str, expected: Any) -> bool:
    """对单个 (field_value, op, expected) 求值。"""
    if op == "eq":
        return field_value == expected
    elif op == "ne":
        return field_value != expected
    elif op == "in":
        # expected 应为 list，field_value 在其中
        if not isinstance(expected, list):
            return False
        return field_value in expected
    elif op == "not_in":
        if not isinstance(expected, list):
            return True
        return field_value not in expected
    elif op == "exists":
        return field_value is not _MISSING and field_value is not None
    elif op == "contains":
        # 字符串子串 或 列表包含
        if isinstance(field_value, str) and isinstance(expected, str):
            return expected in field_value
        if isinstance(field_value, list):
            return expected in field_value
        return False
    else:
        return False


def _eval_leaf(rule: dict, response: dict) -> tuple[bool, str | None]:
    """评估单条叶子规则。"""
    field = rule.get("field", "")
    op = rule.get("op", "eq")
    expected = rule.get("value")

    field_value = resolve_path(response, field)

    # 字段缺失时，只有 exists 操作符需要继续评估（返回 False）
    if field_value is _MISSING and op != "exists":
        return False, None

    matched = _apply_op(field_value, op, expected)

    if matched:
        summary = f"{field} {op} {expected}" if op != "exists" else f"{field} exists"
        return True, summary
    return False, None


def evaluate(completion_config: dict, response: dict) -> tuple[bool, str | None]:
    """评估完成条件。

    Returns:
        (matched, matched_rule_summary)
        matched_rule_summary 是简短描述如 'data.state eq success'，
        用于注入消息时告诉 AI 为什么被唤醒。
    """
    if not completion_config or not response:
        return False, None

    # any_of: 任一条件命中即算完成
    if "any_of" in completion_config:
        for rule in completion_config["any_of"]:
            matched, summary = _eval_leaf(rule, response)
            if matched:
                return True, summary
        return False, None

    # all_of: 全部条件命中才算完成
    if "all_of" in completion_config:
        summaries = []
        for rule in completion_config["all_of"]:
            matched, summary = _eval_leaf(rule, response)
            if not matched:
                return False, None
            summaries.append(summary)
        return True, " AND ".join(s for s in summaries if s)

    # 单条件
    if "field" in completion_config:
        return _eval_leaf(completion_config, response)

    return False, None
