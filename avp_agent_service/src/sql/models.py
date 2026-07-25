from sqlalchemy import Column, String, Integer, JSON, DateTime, Text, Boolean, Float, ForeignKey
from src.sql.database import Base


class Sessions(Base):
    __tablename__ = 'sessions'

    app_name = Column(String, primary_key=True)
    user_id = Column(String, primary_key=True)
    id = Column(String, primary_key=True)
    state = Column(JSON)
    create_time = Column(DateTime)
    update_time = Column(DateTime)


class CcAgentApiRegistry(Base):
    __tablename__ = 'cc_agent_api_registry'

    id = Column(Integer, primary_key=True, autoincrement=True)
    api_code = Column(String(128), unique=True, nullable=False)
    api_name = Column(String(256), nullable=False)
    api_type = Column(String(16), nullable=False, default='query')
    http_method = Column(String(8), nullable=False, default='GET')
    api_path = Column(String(512), nullable=False)
    operation = Column(String(16), default='query')
    description = Column(Text)
    request_schema = Column(JSON)
    response_schema = Column(JSON)
    depends_on = Column(JSON)
    max_calls_per_session = Column(Integer, default=100)
    max_calls_per_turn = Column(Integer, default=0)
    timeout = Column(Integer, default=10)
    # external API 支持
    api_source = Column(String(16), default='internal')       # internal / external
    base_url = Column(String(512))                             # external 时的完整 base URL
    # auth 配置 — JSON 数组: [{"inject":"header","key":"Authorization","value":"Bearer xxx"}, ...]
    # null 表示使用内部鉴权 (get_auth)；支持 inject: header / body / query
    auth_config = Column(JSON)
    response_data_path = Column(String(256))                   # 响应取值路径，如 "data.items"
    # callback 支持
    callback_enabled = Column(Boolean, default=False)            # 总开关
    # callback_config: {"inject": "header"|"body"|"query", "key": "X-Callback-Url"}
    # callback_enabled=true 时才读取此配置
    callback_config = Column(JSON)
    # 异步轮询配对：exec API 对应的 query API code
    poll_query_api = Column(String(128))
    # API 分类（渐进式浏览）
    category = Column(String(64))
    #
    need_user_approval = Column(Boolean, default=False)  # 执行前需要人工审批
    remark = Column(String(256))
    status = Column(String(16), default='active')
    create_time = Column(DateTime)
    last_update = Column(DateTime)
    delete_status = Column(String(16), default='NORMAL')


class CcAgentTurnLog(Base):
    __tablename__ = 'cc_agent_turn_log'

    id             = Column(Integer, primary_key=True, autoincrement=True)
    session_id     = Column(String(256), nullable=True)  # ADK session id，不加 FK（sessions 表为联合主键）
    agent_name     = Column(String(128))
    user_prompt    = Column(Text)
    num_turns      = Column(Integer)
    stop_reason    = Column(String(64))
    is_error       = Column(Boolean)
    total_cost_usd = Column(Float)
    create_time    = Column(DateTime)
    end_time       = Column(DateTime)


class CcAgentToolCallLog(Base):
    __tablename__ = 'cc_agent_tool_call_log'

    id           = Column(Integer, primary_key=True, autoincrement=True)
    turn_id      = Column(Integer, ForeignKey('cc_agent_turn_log.id', ondelete='CASCADE'), nullable=True)
    session_id   = Column(String(256))
    seq          = Column(Integer, nullable=False)
    tool_use_id  = Column(String(128))
    tool_name    = Column(String(128), nullable=False)
    think_before = Column(Text)
    input_params = Column(JSON)
    result       = Column(JSON)
    is_error     = Column(Boolean)
    err_msg      = Column(Text)
    # blue api 专属字段（仅 blue_query_api_docs / blue_exec_api 填充）
    api_code     = Column(String(128), nullable=True)   # 实际调用的 api_code
    api_body     = Column(JSON, nullable=True)           # 请求 body/params（脱敏后）
    api_response = Column(JSON, nullable=True)           # API 业务响应（截断后）
    hitl_status  = Column(String(16), nullable=True)     # HITL 审批状态: null/pending/approved/rejected/timeout
    create_time  = Column(DateTime)
    end_time     = Column(DateTime)


class AvpSession(Base):
    """Engine 侧 avp_session 表的只读模型（共享同一 DB）。

    用于回调流反查 session_sub_id，使写入 avp_event 的 session_sub_id
    与 engine 正常流一致。
    """
    __tablename__ = 'avp_session'

    id              = Column(Integer, primary_key=True, autoincrement=True)
    avp_session_id  = Column(String(255), unique=True, nullable=False, index=True)
    app_name        = Column(String(100), nullable=False)
    user_id         = Column(String(100), nullable=False, index=True)
    session_title   = Column(String(500))
    state           = Column(JSON)
    session_type    = Column(String(64))
    session_sub_id  = Column(String(128))
    project_id      = Column(String(64))
    create_time     = Column(DateTime)
    update_time     = Column(DateTime)
    delete_status   = Column(Integer, default=0)


class AvpEvent(Base):
    """Engine 侧 avp_event 表的写入模型（共享同一 DB）。

    仅用于回调流补写事件，使前端历史记录完整。
    字段定义与 engine src/sql/models.py 保持一致。
    """
    __tablename__ = 'avp_event'

    id              = Column(Integer, primary_key=True, autoincrement=True)
    session_sub_id  = Column(String(128), nullable=False, index=True)
    event_type      = Column(String(64), nullable=False)
    event_content   = Column(JSON)
    author          = Column(String(256))
    role            = Column(String(32))
    text_content    = Column(Text)
    thought         = Column(Integer, default=0)
    function_call   = Column(JSON)
    function_response = Column(JSON)
    inline_data     = Column(JSON)
    transfer_info   = Column(JSON)
    error_info      = Column(JSON)
    indent_type     = Column(String(32))
    to_agent        = Column(String(256))
    data            = Column(JSON)
    final           = Column(String(64))
    display_type    = Column(String(32))
    create_time     = Column(DateTime)
    delete_status   = Column(Integer, default=0)


class CcAsyncPoll(Base):
    """异步任务轮询记录 — AI 注册后由后台 AsyncTaskPoller 驱动。"""
    __tablename__ = 'cc_async_poll'

    id                = Column(Integer, primary_key=True, autoincrement=True)
    poll_id           = Column(String(64), unique=True, nullable=False, index=True)
    session_id        = Column(String(256), nullable=False, index=True)
    user_uid          = Column(Integer, nullable=False)
    app_name          = Column(String(64), nullable=False, default='avp')
    # 触发方 exec API
    exec_api_code     = Column(String(128))
    exec_api_response = Column(JSON)
    # 待轮询的 query API
    query_api_code    = Column(String(128), nullable=False)
    query_params      = Column(JSON)
    # 轮询参数
    poll_interval     = Column(Integer, nullable=False, default=30)
    max_polls         = Column(Integer, nullable=False, default=60)
    poll_count        = Column(Integer, nullable=False, default=0)
    next_poll_time    = Column(DateTime, nullable=False, index=True)
    # 完成条件 JSON: {"field":"data.state","op":"eq","value":"success"} 或 {"any_of":[...]}
    completion_config = Column(JSON, nullable=False)
    # AI 提供的上下文描述
    context_message   = Column(Text)
    # 运行时状态
    status            = Column(String(16), default='polling')   # polling/completed/failed/timeout/cancelled
    last_poll_result  = Column(JSON)
    last_error        = Column(Text)
    create_time       = Column(DateTime)
    expire_time       = Column(DateTime)
    complete_time     = Column(DateTime)


class CcAgentCallback(Base):
    __tablename__ = 'cc_agent_callback'

    id              = Column(Integer, primary_key=True, autoincrement=True)
    callback_token  = Column(String(64), unique=True, nullable=False, index=True)
    session_id      = Column(String(256), nullable=False)
    user_uid        = Column(Integer, nullable=False)
    app_name        = Column(String(64), nullable=False, default='avp')
    api_code        = Column(String(128), nullable=False)
    status          = Column(String(16), default='pending')   # pending / completed / expired
    request_payload = Column(JSON)                             # 原始请求参数
    api_response    = Column(JSON)                             # exec API 调用返回结果
    response_payload = Column(JSON)                            # 云商回调推送数据
    create_time     = Column(DateTime)
    expire_time     = Column(DateTime)
    complete_time   = Column(DateTime)
