# AVP Agent Service

基于FastAPI的智能代理服务

## 项目结构

```
avp_agent_service/
├── src/
│   ├── __init__.py
│   ├── app.py          # FastAPI应用入口
│   └── agents/
│       ├── __init__.py
│       ├── agent.py     # 代理实现
│       ├── root_agent.py # 根代理定义
│       └── root_agent.yaml # 根代理配置
├── conf/               # 配置文件目录
├── logs/               # 日志目录
├── requirements.txt    # 项目依赖
├── run.py             # 启动脚本
├── vertex_auth.json   # Google Cloud认证配置
└── README.md          # 项目说明
```

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 启动服务

#### 方式一：使用启动脚本
```bash
python run.py
```

#### 方式二：直接运行app.py
```bash
cd src
python app.py
```

#### 方式三：使用uvicorn命令
```bash
uvicorn src.app:app --host 0.0.0.0 --port 8000 --reload
```

### 3. 配置Google Cloud认证

确保 `vertex_auth.json` 文件包含正确的Google Cloud认证信息。

### 4. 访问服务

- API文档：http://localhost:8000/docs
- ReDoc文档：http://localhost:8000/redoc
- 健康检查：http://localhost:8000/health
- 服务状态：http://localhost:8000/api/v1/status
- 代理列表：http://localhost:8000/api/v1/agents

## API端点

### 基础端点
- `GET /` - 根路径，返回API基本信息
- `GET /health` - 健康检查
- `GET /api/v1/status` - 获取服务状态

### 代理相关端点
- `GET /api/v1/agents` - 列出可用的代理
- `POST /api/v1/chat` - 与根代理对话
- `POST /api/v1/agents/{agent_name}/chat` - 与特定代理对话

## 代理系统

### Root Agent (根代理)
- **名称**: `root_agent`
- **功能**: 作为主入口点，路由查询到适当的专门代理
- **工具**: `process_query`, `get_agent_info`
- **输入模式**: `RootAgentInput`
- **输出模式**: `RootAgentOutput`

### 专门代理
1. **Capital Agent with Tool** (`capital_agent_with_tool`)
   - 使用工具查找首都城市信息
   - 工具: `get_capital_city`

2. **Structured Info Agent** (`structured_info_agent_schema`)
   - 提供结构化的国家信息输出
   - 使用输出模式而非工具

## 解决 root_agent 错误

如果遇到 `ValueError: No root_agent found for 'agents'` 错误，请确保：

1. `src/agents/root_agent.yaml` 文件存在
2. `src/agents/root_agent.py` 文件存在
3. Google ADK 依赖已正确安装
4. 认证配置正确

## 特性

- ✅ FastAPI框架
- ✅ 自动API文档生成
- ✅ CORS支持
- ✅ 全局异常处理
- ✅ 日志记录
- ✅ 健康检查端点
- ✅ 启动/关闭事件处理
- ✅ Google ADK集成
- ✅ 多代理系统
- ✅ 根代理路由
- ✅ 会话管理

## 开发

项目使用Python 3.8+，主要依赖包括：

- FastAPI - Web框架
- Uvicorn - ASGI服务器
- Pydantic - 数据验证
- Starlette - ASGI框架
