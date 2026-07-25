"""
回调流事件持久化 — 将 ADK Event 写入 engine 的 avp_event 表

正常 SSE 流由 engine 消费并写入 avp_event；回调流绕过了 engine，
需要在 avp_agent_service 侧直接补写，确保前端历史记录完整。

字段映射逻辑与 engine `save_event` / `_determine_event_type` 对齐。
"""
import json
import logging
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from google.adk.events.event import Event
from src.sql.database import SessionLocal
from src.sql.models import AvpEvent, AvpSession

from src.agents.input import ROOT_AGENT_NAME

logger = logging.getLogger("avp_agent_service")

# 缓存 ADK session_id → engine session_sub_id 映射，避免每个事件都查库
# 使用 LRU 淘汰策略，防止长期运行导致内存无限增长
_SESSION_SUB_ID_CACHE_MAX = 1024
_session_sub_id_cache: OrderedDict[str, Optional[str]] = OrderedDict()


def _cache_put(key: str, value: Optional[str]) -> None:
    """写入 LRU 缓存，超出容量时淘汰最旧条目。"""
    _session_sub_id_cache[key] = value
    _session_sub_id_cache.move_to_end(key)
    while len(_session_sub_id_cache) > _SESSION_SUB_ID_CACHE_MAX:
        _session_sub_id_cache.popitem(last=False)

# 与 run.py 保持一致
FINAL_ALLOWED_AGENTS = {
    ROOT_AGENT_NAME,
    "mix_project_agent_v2",
    "mix_project_agent_v3",
    "blueneo_main_agent",
    "claude_agent",
}

DISPLAY_TEXT_ALLOWED_AGENTS = FINAL_ALLOWED_AGENTS

# indent 计算用的 agent 分组
ROOT_AGENTS = {ROOT_AGENT_NAME}
MAIN_AGENTS = {"mix_project_agent_v3", "blueneo_main_agent"}


def _determine_event_type(event_data: Dict[str, Any]) -> str:
    """映射 engine _determine_event_type 逻辑。"""
    if event_data.get("thought"):
        return "thought"

    fn_name = event_data.get("function_name")
    has_fc = event_data.get("function_call")
    has_fr = event_data.get("function_response")
    has_error = event_data.get("error")

    if fn_name == "transfer_to_agent":
        if has_fr and has_error:
            return "transfer_to_agent_error"
        if has_fr:
            return "transfer_to_agent_response"
        if has_fc:
            if event_data.get("from_root"):
                return "text"
            return "transfer_to_agent"
        if has_error:
            return "transfer_to_agent_error"

    if has_fc:
        return "functionCall"
    if has_fr:
        if has_error:
            return "functionResponseError"
        return "functionResponse"

    return "text"


def _determine_display_type(event_type: str) -> Optional[str]:
    """映射 engine _determine_display_type 逻辑。"""
    if event_type in ("text", "transfer_to_agent"):
        return "text"
    if event_type == "thought":
        return "thought"
    if event_type in ("functionCall", "functionResponse", "functionResponseError"):
        return "url"
    return None


def _calculate_indent_type(event_data: Dict[str, Any], event_type: str) -> Optional[str]:
    """简化版 indent_type 计算。"""
    if event_data.get("final"):
        return "outdent"
    fn_name = event_data.get("function_name")
    if fn_name == "transfer_to_agent" and event_data.get("function_call"):
        author = event_data.get("author", "")
        to_agent = event_data.get("to_agent", "")
        if event_data.get("to_root"):
            return "outdent"
        if event_data.get("from_root"):
            return "indent"
        if author in MAIN_AGENTS and to_agent not in MAIN_AGENTS:
            return "indent"
        if author not in MAIN_AGENTS and to_agent in MAIN_AGENTS:
            return "outdent"
        if author not in MAIN_AGENTS and to_agent not in MAIN_AGENTS:
            return "same"
    return None


# 跳过不需要持久化的事件类型
_SKIP_EVENT_TYPES = {"transfer_to_agent_response", "transfer_to_agent_error"}


def _resolve_engine_session_sub_id(adk_session_id: str) -> Optional[str]:
    """通过 ADK session_id 反查 avp_session 表，获取 engine 侧使用的 session_sub_id。

    engine 的 avp_session 表中 session_sub_id 可能与 ADK session_id 不同
    （creation/generation 拆分场景）。回调写入 avp_event 必须使用 engine 的值，
    否则前端历史查询对不上。

    查询策略：用 ADK session_id 匹配 sessions 表（ADK 自己的表）的 id 字段，
    再用同一 session 的信息关联 avp_session。但更直接的方式：
    avp_session 中有行的 session_sub_id 就是 ADK session_id（creation 类型），
    直接查即可。如果找不到，说明 engine 用了不同的 sub_id，需要从 sessions 表
    反向关联。

    实际上 engine 在发起 SSE 请求时，payload 里的 session_id 就是
    avp_session.session_sub_id（见 engine service.py line 2077）。
    而 ADK Runner 收到后把它作为 session_id 使用。
    所以 ADK sessions 表的 id 字段 == avp_session.session_sub_id。

    但如果 ADK 内部产生了新的 session（如 claude sub-agent 的 session），
    那个 session_id 就不是 avp_session.session_sub_id 了。

    最可靠的方式：在 avp_event 表中找到同一对话中已有的事件，取其 session_sub_id。
    """
    if adk_session_id in _session_sub_id_cache:
        _session_sub_id_cache.move_to_end(adk_session_id)
        return _session_sub_id_cache[adk_session_id]

    try:
        with SessionLocal() as db:
            # 方案1：直接在 avp_session 表查（ADK session_id == session_sub_id 的情况）
            row = db.query(AvpSession).filter(
                AvpSession.session_sub_id == adk_session_id,
                AvpSession.delete_status == 0,
            ).first()
            if row:
                _cache_put(adk_session_id, row.session_sub_id)
                return row.session_sub_id

            # 方案2：ADK session_id 不直接等于 avp_session.session_sub_id，
            # 通过 ADK sessions 表找到 root session，再映射回 avp_session
            from src.sql.models import Sessions as AdkSessions
            adk_session = db.query(AdkSessions).filter(
                AdkSessions.id == adk_session_id,
            ).first()
            if adk_session:
                # ADK 的 app_name + user_id 下可能有多个 session，
                # 但 avp_session 里存的 session_sub_id 应该是 root session 的 id
                # 尝试用同一 user_id 下最近的 avp_session 匹配
                avp_row = db.query(AvpSession).filter(
                    AvpSession.user_id == adk_session.user_id,
                    AvpSession.delete_status == 0,
                ).order_by(AvpSession.create_time.desc()).first()
                if avp_row and avp_row.session_sub_id:
                    _cache_put(adk_session_id, avp_row.session_sub_id)
                    logger.info(
                        f"[CallbackWriter] ADK session {adk_session_id} → "
                        f"engine session_sub_id {avp_row.session_sub_id} (via user_id fallback)"
                    )
                    return avp_row.session_sub_id

            logger.warning(f"[CallbackWriter] 无法解析 engine session_sub_id, adk_session_id={adk_session_id}")
            _cache_put(adk_session_id, None)
            return None
    except Exception as e:
        logger.error(f"[CallbackWriter] 反查 session_sub_id 失败: {e}")
        return None


def _adk_event_to_data(event: Event) -> Optional[Dict[str, Any]]:
    """将 ADK Event 转为 print_event 风格的 dict（与 engine 消费的 SSE 格式一致）。

    返回 None 表示该事件不需要持久化。
    """
    if not event or not event.content or not event.content.parts:
        return None

    from src.session.session_service import FN_NAME_TO_DESCRIPTION, AGENT_NAME_TO_DESCRIPTION
    from src.actions.run import add_function_call_description
    from src.utils.response_parser import ResponseParser
    from src.agents.claude_agent.cc_tool_config import resolve_fn_description

    data: Dict[str, Any] = {}
    for part in event.content.parts:
        if part.text:
            data["text"] = part.text
        if part.thought:
            data["thought"] = True
        if part.function_call:
            fn_name = part.function_call.name
            data["function_name"] = fn_name
            data["function_call"] = True
            if part.function_call.id:
                data["function_call_id"] = part.function_call.id
            args = part.function_call.args
            if fn_name == "transfer_to_agent" and args:
                agent_name = args.get("agent_name", "")
                data["to_agent"] = agent_name
                if agent_name == ROOT_AGENT_NAME:
                    data["to_root"] = True
                if event.author == ROOT_AGENT_NAME:
                    data["from_root"] = True
                if AGENT_NAME_TO_DESCRIPTION.get(agent_name):
                    data["text"] = AGENT_NAME_TO_DESCRIPTION.get(agent_name)
            if "text" not in data and fn_name:
                data["text"] = FN_NAME_TO_DESCRIPTION.get(fn_name) or resolve_fn_description(fn_name) or fn_name
            if args:
                try:
                    sub_data = add_function_call_description(fn_name, args)
                    if sub_data:
                        data["data"] = sub_data
                except Exception:
                    pass
        if part.function_response:
            fn_name = part.function_response.name
            data["function_name"] = fn_name
            data["function_response"] = True
            if part.function_response.id:
                data["function_call_id"] = part.function_response.id
            if fn_name != "transfer_to_agent":
                resp = part.function_response.response
                tool_description = FN_NAME_TO_DESCRIPTION.get(fn_name) or resolve_fn_description(fn_name) or ""
                display_text, has_error, error_detail = ResponseParser.parse_response(
                    response=resp, tool_name=fn_name, tool_description=tool_description,
                )
                data["text"] = display_text
                if has_error:
                    data["error"] = True
                    if error_detail:
                        data["error_detail"] = error_detail

    if event.author:
        data["author"] = event.author
    data["role"] = event.content.role if event.content.role else "model"

    if event.is_final_response() and event.author in FINAL_ALLOWED_AGENTS:
        data["final"] = True

    return data if data else None


def save_callback_event(adk_session_id: str, event: Event) -> Optional[int]:
    """将单个 ADK Event 持久化到 avp_event 表。

    adk_session_id: ADK Runner 的 session_id，会自动解析为 engine 的 session_sub_id。
    返回新插入的 event id，如果跳过则返回 None。
    """
    # 解析 engine 侧的 session_sub_id
    session_sub_id = _resolve_engine_session_sub_id(adk_session_id)
    if not session_sub_id:
        logger.warning(f"[CallbackWriter] 跳过事件写入：无法解析 session_sub_id, adk={adk_session_id}")
        return None

    event_data = _adk_event_to_data(event)
    if not event_data:
        return None

    event_type = _determine_event_type(event_data)

    # 跳过不需要持久化的事件
    if event_type in _SKIP_EVENT_TYPES:
        return None
    # thought + final 跳过
    if event_type == "thought" and event_data.get("final"):
        return None

    display_type = _determine_display_type(event_type)
    indent_type = _calculate_indent_type(event_data, event_type)

    # 构建 function_call / function_response JSON
    fc_json = None
    fr_json = None
    if event_data.get("function_call"):
        fc_json = {"function_name": event_data.get("function_name"), "text": event_data.get("text")}
    if event_data.get("function_response"):
        fr_json = {"function_name": event_data.get("function_name"), "text": event_data.get("text")}

    final_value = "true" if event_data.get("final") else None

    # 构建完整 event_content（raw，用于调试/回溯）
    event_content = event_data.copy()

    now = datetime.now(timezone.utc)

    row = AvpEvent(
        session_sub_id=session_sub_id,
        event_type=event_type,
        event_content=event_content,
        author=event_data.get("author"),
        role=event_data.get("role"),
        text_content=event_data.get("text"),
        thought=1 if event_data.get("thought") else 0,
        function_call=fc_json,
        function_response=fr_json,
        inline_data=None,
        transfer_info=None,
        error_info=None,
        indent_type=indent_type,
        to_agent=event_data.get("to_agent"),
        data=event_data.get("data"),
        display_type=display_type,
        final=final_value,
        create_time=now,
        delete_status=0,
    )

    try:
        with SessionLocal() as db:
            # 去重：final text 事件若与前一条同 author+text 的非 final 行重复，则更新而非插入
            if event_type == "text" and final_value and row.text_content:
                prev = db.query(AvpEvent).filter(
                    AvpEvent.session_sub_id == session_sub_id,
                    AvpEvent.event_type == "text",
                    AvpEvent.author == row.author,
                    AvpEvent.text_content == row.text_content,
                    AvpEvent.final.is_(None),
                ).order_by(AvpEvent.id.desc()).first()
                if prev:
                    prev.final = final_value
                    prev.indent_type = indent_type
                    db.commit()
                    logger.info(f"[CallbackWriter] 去重更新 avp_event: id={prev.id}, type={event_type}, author={prev.author} (final)")
                    return prev.id

            db.add(row)
            db.commit()
            db.refresh(row)
            logger.info(f"[CallbackWriter] 写入 avp_event: id={row.id}, type={event_type}, author={row.author}")
            return row.id
    except Exception as e:
        logger.error(f"[CallbackWriter] 写入 avp_event 失败: {e}")
        return None


def save_callback_user_message(adk_session_id: str, query: str) -> Optional[int]:
    """将回调触发的用户消息也写入 avp_event（role=user），保持历史完整。"""
    session_sub_id = _resolve_engine_session_sub_id(adk_session_id)
    if not session_sub_id:
        logger.warning(f"[CallbackWriter] 跳过用户消息写入：无法解析 session_sub_id, adk={adk_session_id}")
        return None

    now = datetime.now(timezone.utc)
    row = AvpEvent(
        session_sub_id=session_sub_id,
        event_type="text",
        event_content={"text": query, "role": "user"},
        author="user",
        role="user",
        text_content=query,
        thought=0,
        display_type="text",
        create_time=now,
        delete_status=0,
    )
    try:
        with SessionLocal() as db:
            db.add(row)
            db.commit()
            db.refresh(row)
            logger.info(f"[CallbackWriter] 写入回调用户消息: id={row.id}")
            return row.id
    except Exception as e:
        logger.error(f"[CallbackWriter] 写入回调用户消息失败: {e}")
        return None
