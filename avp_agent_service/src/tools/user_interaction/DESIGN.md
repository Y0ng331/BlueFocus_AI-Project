# 用户交互模块设计文档

## 1. 问题

Claude Agent 运行在 SDK 模式下，内置 `AskUserQuestion` 由 CLI 子进程自行执行，无法与前端用户真正交互。
SDK 不提供 tool result 注入接口，无法拦截内置工具并替换返回值。

## 2. 设计思路

**不阻塞、不等待**。交互拆成两个独立的 Agent turn：

1. **Turn 1**：Agent 调用 MCP tool → tool 立即返回 → Agent 结束本轮
2. **Turn 2**：用户在前端填完表单 → 通过正常 chat 接口提交 → Agent 下一轮拿到数据继续

### 2.0 mode 参数

工具支持两种模式，通过 `mode` 参数区分：

| mode | 说明 | 按钮 | 后续 text 截断 | per-turn 计数 |
|---|---|---|---|---|
| `form`（默认） | 表单模式，用户填写后提交 | 确认 + 取消 | 截断 | 受限（每轮 1 次） |
| `preview` | 预览模式，纯展示 | 无 | 不截断 | 不限 |

**form 模式流程**（两个 turn）：

```
Turn 1:
  用户: "帮我用霸总复仇记做一批短剧广告"
    ↓
  Agent: 分析素材、规划子任务
    ↓
  Agent: 调用 ask_user_interact(mode="form", type="drama_ad_config", ...)
    ↓
  MCP tool: 校验 tabs → 注入 context → 立即返回 {"status": "success"}
    ↓
  前端: 收到 function_call 事件，识别 mode="form"，渲染表单 + 确认/取消按钮
  后端: 检测到交互工具调用，截断本轮后续 text 事件

                    ── 用户在前端操作表单 ──

Turn 2:
  前端: 用户点击「确认」→ 将表单数据作为下一条 chat 消息发送
    ↓
  Agent: 收到用户的表单数据 JSON，继续执行
```

**preview 模式流程**（单 turn 内完成）：

```
Turn 1:
  Agent: 完成视频生成任务
    ↓
  Agent: 调用 ask_user_interact(mode="preview", type="result_preview", ...)
    ↓
  MCP tool: 校验 tabs → 注入 context → 立即返回 {"status": "success"}
    ↓
  前端: 收到 function_call 事件，识别 mode="preview"，渲染内容（无按钮）
    ↓
  Agent: 继续输出总结文字或调用其他工具（不截断）
```

### 2.1 为什么不阻塞

- 不需要 Broker / Redis pub/sub / 专用 endpoint
- 不需要修改 SSE 事件流机制
- 不怕超时（turn 已结束，进程已退出）
- 复用现有 chat 接口，前端改动最小

### 2.2 Tool Result

Agent 调用 MCP tool 后必须收到 tool result 才能继续正常的消息流。
**tool handler 直接返回一个正常响应**，Agent 收到后自然结束 turn。

### 2.3 尾部文字截断

Agent 收到 tool result 后可能还会生成一段文字（如"请在表单中确认"），
与交互 UI 混在一起影响体验。

**处理方式：后端截断（仅 form 模式）**。`run.py` / `run_async.py` 的事件推送逻辑中，
检测到交互类 tool call 且 `mode` 为 `form`（或未指定）时，标记 `_interaction_mute = True`，
本轮剩余的 text 事件不推送给前端。`preview` 模式不截断。

```python
# run.py print_event 伪码
if function_name and function_name.startswith("mcp__blue-api__ask_user_"):
    mode = function_args.get("mode", "form")
    if mode == "form":
        _interaction_mute = True  # 后续 text 静音

if _interaction_mute and event_has_text and not event.turn_complete:
    continue  # 不推送
```

---

## 3. 工具定义

### 3.1 ask_user_interact — 通用多 Tab 表单交互

**MCP tool name**: `ask_user_interact`
**LLM 可见名**: `mcp__blue-api__ask_user_interact`

#### 输入参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `interaction_type` | `string` | ✅ | 交互类型标识，前端据此选择渲染方式 |
| `title` | `string` | ✅ | 标题 |
| `tabs` | `list[dict]` | ✅ | Tab 页签列表 |
| `mode` | `string` | ❌ | `form`（默认）= 表单模式；`preview` = 预览模式，无按钮 |
| `context` | `dict` | ❌ | 上下文参数，`project_id` 等由系统自动注入 |

#### Tab 结构

```typescript
interface Tab {
  key: string;          // tab 唯一标识（全局唯一）
  label: string;        // tab 标签文字
  description?: string; // tab 说明（可选）
  fields: Field[];      // 表单字段列表（1-12 个）
}
```

**约束**：最多 5 个 tab，每个 tab 最多 12 个 field。

#### Field 结构

```typescript
interface MediaValue {
  url: string;           // 公网可访问的资源地址
  name: string;          // 资源显示名称（如 "封面图.jpg"）
  media_type: string;    // "image" | "video" | "audio"
}

interface Field {
  key: string;           // 字段唯一标识（同一 tab 内唯一）
  type: FieldType;       // 字段类型
  label: string;         // 显示标签（info 类型可省略）
  value?: any;           // 默认值（media_info 时为 MediaValue）
  required?: boolean;    // 是否必填，默认 false
  description?: string;  // 字段说明
  // 各类型专属属性 ↓
  placeholder?: string;  // text / textarea
  rows?: number;         // textarea
  min?: number;          // number
  max?: number;          // number
  step?: number;         // number
  min_limit?: number;    // range
  max_limit?: number;    // range
  options?: Option[];    // select / multi_select（必须提供）
  content?: string;      // info（必须提供，markdown）
  accept?: string[];     // media_info：允许的 media_type，如 ["image", "video"]
  preview?: boolean;     // media_info：前端是否展示预览，默认 true
}

type FieldType =
  | "text"               // 单行文本
  | "textarea"           // 多行文本
  | "number"             // 数字输入
  | "range"              // 范围 {min, max}
  | "select"             // 单选下拉（必须提供 options）
  | "multi_select"       // 多选（必须提供 options）
  | "checkbox"           // 布尔开关
  | "info"               // 纯展示文本（必须提供 content）
  | "media_info";         // 多媒体资源 URL（value 为 MediaValue 对象）

interface Option {
  label: string;
  value: string;
}
```

#### Context 自动注入

tool handler 自动从 `CCToolCallCtx` 注入缺失的上下文字段：
- `project_id`
- `mix_project_id`
- `shooting_id`
- `user_uid`

LLM 传入的 context 字段优先级更高（不会被覆盖）。

### 3.2 ask_user_confirm — 简单确认

**MCP tool name**: `ask_user_confirm`

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `title` | `string` | ✅ | 确认标题 |
| `message` | `string` | ✅ | 确认描述 |
| `confirm_label` | `string` | ✅ | 确认按钮文案 |
| `cancel_label` | `string` | ✅ | 取消按钮文案 |

---

## 4. SSE 事件格式

交互数据通过 **tool call 的 function_call 参数**传递，不引入新事件类型：

```json
{
  "function_call": true,
  "function_name": "ask_user_interact",
  "function_args": {
    "interaction_type": "drama_ad_config",
    "title": "短剧广告配置",
    "mode": "form",
    "context": {
      "project_id": "xxx",
      "mix_project_id": 123,
      "user_uid": 10001
    },
    "tabs": [
      {
        "key": "batch_1",
        "label": "第1集-第5集",
        "fields": [
          { "key": "output_count", "type": "number", "label": "生成数量", "value": 3, "min": 1, "max": 10 },
          { "key": "duration", "type": "range", "label": "时长(秒)", "value": { "min": 30, "max": 60 }, "min_limit": 10, "max_limit": 120 },
          { "key": "transition", "type": "select", "label": "转场", "options": [
            { "label": "白色溶解", "value": "dissolve_white" },
            { "label": "无", "value": "none" }
          ], "value": "dissolve_white" },
          { "key": "enable_subtitle", "type": "checkbox", "label": "添加字幕", "value": true }
        ]
      }
    ]
  },
  "author": "claude_agent"
}
```

前端识别规则：
```javascript
if (event.function_call && event.function_name?.startsWith("ask_user_")) {
  const { interaction_type, title, tabs, context, mode = "form" } = event.function_args;
  if (mode === "preview") {
    renderPreviewPanel(interaction_type, title, tabs, context);
  } else {
    renderInteractForm(interaction_type, title, tabs, context);
  }
}
```

---

## 5. 用户响应格式

用户填完表单后，前端将数据作为 **下一条 chat 消息** 发送到 `/api/avp/adk/run/`：

### 确认

```json
{
  "query": "{\"interaction_response\": true, \"interaction_type\": \"drama_ad_config\", \"action\": \"confirm\", \"data\": {\"batch_1\": {\"output_count\": 3, \"duration\": {\"min\": 30, \"max\": 60}, \"intro_video\": {\"video_id\": \"v_xxx\"}, \"transition\": \"dissolve_white\"}, \"batch_2\": {...}}}",
  "magic_vars": { ... }
}
```

### 取消

```json
{
  "query": "{\"interaction_response\": true, \"interaction_type\": \"drama_ad_config\", \"action\": \"cancel\"}",
  "magic_vars": { ... }
}
```

响应数据按 `tab.key` 分组，每个 tab 下以 `field.key` 为键。

---

## 6. 示例场景

### 6.1 短剧广告配置（多 Tab）

```python
await ask_user_interact(
    interaction_type="drama_ad_config",
    title="霸总复仇记 - 短剧广告配置",
    tabs=[
        {
            "key": "batch_1",
            "label": "第1-5集",
            "fields": [
                {"key": "episode_count", "type": "number", "label": "选集数量",
                 "value": 5, "min": 1, "max": 20},
                {"key": "output_count", "type": "number", "label": "生成数量",
                 "value": 3, "min": 1, "max": 10},
                {"key": "duration", "type": "range", "label": "时长(秒)",
                 "value": {"min": 30, "max": 60}, "min_limit": 10, "max_limit": 120},
                {"key": "transition", "type": "select", "label": "转场",
                 "options": [{"label": "溶解", "value": "dissolve"}, {"label": "无", "value": "none"}],
                 "value": "dissolve"},
            ]
        },
        {
            "key": "batch_2",
            "label": "第6-10集",
            "fields": [...]
        }
    ],
    context={}  # project_id 等由系统自动注入
)
```

### 6.2 简单选择（单 Tab）

```python
await ask_user_interact(
    interaction_type="style_select",
    title="选择视频风格",
    tabs=[{
        "key": "main",
        "label": "风格选择",
        "fields": [
            {"key": "style", "type": "select", "label": "风格",
             "options": [
                 {"label": "电影感", "value": "cinematic"},
                 {"label": "vlog", "value": "vlog"},
                 {"label": "快节奏", "value": "fast_paced"},
             ], "required": True},
            {"key": "note", "type": "textarea", "label": "补充说明",
             "placeholder": "可选，描述其他需求"},
        ]
    }]
)
```

### 6.3 多媒体资源（media_info）

```python
await ask_user_interact(
    interaction_type="material_upload",
    title="素材资源配置",
    tabs=[{
        "key": "materials",
        "label": "素材",
        "fields": [
            {"key": "cover", "type": "media_info", "label": "封面图",
             "accept": ["image"], "required": True,
             "value": {"url": "https://cdn.example.com/cover.jpg",
                       "name": "封面图.jpg", "media_type": "image"}},
            {"key": "bgm", "type": "media_info", "label": "背景音乐",
             "accept": ["audio"],
             "description": "请提供公网可访问的音频 URL"},
            {"key": "intro_video", "type": "media_info", "label": "片头视频",
             "accept": ["video"]},
        ]
    }]
)
```

用户响应中 media_info 字段返回同样的 `{url, name, media_type}` 对象：
```json
{"materials": {"cover": {"url": "https://...", "name": "封面.png", "media_type": "image"}}}
```

### 6.4 预览模式（preview）

生成结果展示，无确认/取消按钮：

```python
await ask_user_interact(
    interaction_type="result_preview",
    title="视频生成结果",
    mode="preview",
    tabs=[{
        "key": "results",
        "label": "生成结果",
        "fields": [
            {"key": "video_1", "type": "media_info", "label": "方案一",
             "value": {"url": "https://cdn.example.com/v1.mp4",
                       "name": "方案一.mp4", "media_type": "video"}},
            {"key": "video_2", "type": "media_info", "label": "方案二",
             "value": {"url": "https://cdn.example.com/v2.mp4",
                       "name": "方案二.mp4", "media_type": "video"}},
            {"key": "summary", "type": "info",
             "content": "共生成 2 个视频方案，点击可预览"},
        ]
    }],
    context={}
)
```

---

## 7. 需要改动的文件

| 文件 | 改动 |
|---|---|
| `src/tools/user_interaction/mcp_tools.py` | ✅ 改造为通用 `ask_user_interact` + `ask_user_confirm` |
| `src/tools/blue_api_mcp_server.py` | ✅ 集成交互 tools 到 blue-api server |
| `src/agents/claude_agent/claude_agent.py` | ✅ `allowed_tools` 加入新 tool |
| `src/actions/run.py` | 🔲 交互工具调用后截断尾部 text（后续） |
| `src/actions/run_async.py` | 🔲 同上（后续） |
| `src/agents/claude_agent/system_prompt.py` | 🔲 添加交互工具使用说明（后续） |

不需要新 endpoint、不需要 Broker、不需要 Redis。

---

## 8. 扩展

后续新增交互类型只需：
1. 定义新的 `interaction_type` 字符串
2. 用 tabs/fields 组合出表单结构（不需要改后端代码）
3. 前端注册对应渲染组件（或用通用渲染器）

| Tool | interaction_type | mode | 场景 |
|---|---|---|---|
| `ask_user_interact` | `drama_ad_config` | `form` | 短剧广告配置 |
| `ask_user_interact` | `mix_project_review` | `form` | 混剪工程配置确认 |
| `ask_user_interact` | `style_select` | `form` | 风格选择 |
| `ask_user_interact` | `material_confirm` | `form` | 素材确认 |
| `ask_user_interact` | `result_preview` | `preview` | 生成结果预览 |
| `ask_user_confirm` | `simple_confirm` | — | 简单确认（是/否） |

---

## 9. 前端适配指南（preview 模式）

### 9.1 改动范围

仅需在现有 `ask_user_interact` 渲染逻辑中增加 `mode` 判断，不引入新组件。

### 9.2 识别 mode

从 `function_args` 中读取 `mode` 字段，缺省为 `"form"`：

```javascript
const { interaction_type, title, tabs, context, mode = "form" } = event.function_args;
```

### 9.3 form vs preview 渲染差异

| 维度 | form（默认） | preview |
|---|---|---|
| 确认/取消按钮 | 显示 | **隐藏** |
| 表单字段可编辑 | 是 | **否**（只读展示） |
| 用户提交 interaction_response | 是 | **否**（无需提交） |
| tabs/fields 渲染 | 复用现有逻辑 | 复用现有逻辑 |
| media_info 预览 | 正常渲染 | 正常渲染 |
| info markdown | 正常渲染 | 正常渲染 |

### 9.4 伪代码

```javascript
function renderInteraction(event) {
  const { interaction_type, title, tabs, context, mode = "form" } = event.function_args;
  const isPreview = mode === "preview";

  // tabs + fields 渲染逻辑完全复用
  const panel = renderTabsAndFields(title, tabs, context);

  if (isPreview) {
    // 预览模式：所有输入型字段设为 disabled/readonly
    panel.querySelectorAll("input, select, textarea").forEach(el => el.disabled = true);
    // 隐藏底部按钮栏
    panel.querySelector(".action-buttons")?.remove();
  } else {
    // 表单模式：正常显示确认/取消按钮
    panel.querySelector(".confirm-btn").onclick = () => submitInteractionResponse(tabs, context);
    panel.querySelector(".cancel-btn").onclick = () => cancelInteraction(interaction_type);
  }
}
```

### 9.5 注意事项

- **后端不截断 preview 模式的后续文字**：form 模式下后端会 mute 掉 tool call 之后的 text 事件，preview 模式不会。前端需要正常渲染 preview 之后的 text 消息。
- **不需要新的 SSE 事件类型**：preview 和 form 用同一个 `ask_user_interact` function_call，只是 `mode` 字段不同。
- **preview 可能在同一轮出现多次**：form 模式每轮限 1 次，但 preview 不限，前端应支持同一轮消息流中渲染多个 preview 面板。
