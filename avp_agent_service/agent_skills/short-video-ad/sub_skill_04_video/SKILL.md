# sub_skill_04_video — 视频片段生成

## 目标

根据分镜脚本和创作蓝图，并发为每个 scene 生成 AI 视频片段。

## 执行规则

**规则 1: Bash timeout 设为 2700000（45 分钟）**

**规则 2: 局部重跑用 `--scene-overrides`（唯一方式）**

**规则 3: 系统依赖：需要安装 FFmpeg**（音频裁剪时使用）

**规则 4: 看结果文件 `status` 判断完成**
- `completed` → 全部成功（已回填蓝图）
- `partial_failed` → 部分失败（不回填蓝图，用 --scene-overrides 重试）
- `failed` → 全部失败

## 步骤

### 1. 全量生成

```
run_python_script: tools/produce_videos.py
args: --storyboard <storyboard_json_path>
```

### 2. 局部重跑

```
run_python_script: tools/produce_videos.py
args: --storyboard <storyboard_path> --scene-overrides '{"1": {}, "4": {"prompt": "新prompt", "duration": 5}}'
```

**scene-overrides 行为**：
- 自动从蓝图 `generated_videos` 取最新基准文件
- 未指定字段自动从基准复用（prompt/duration/assets）
- 有 `prompt` → 跳过 LLM，直接用
- 空对象 `{}` → 复用基准 prompt 重跑
- 未出现的 scene → 从基准文件直接复制

### 3. 参数说明

| 参数 | 必填 | 说明 |
|------|------|------|
| `--storyboard` | 是 | 分镜脚本 JSON 路径 |
| `--blueprint` | 否 | 蓝图路径（默认从脚本 meta 读取） |
| `--scene-overrides` | 否 | 局部重跑 JSON（文件路径或内联字符串） |
| `--based-on` | 否 | 手动指定基准结果文件 |
| `--scenes` | 否 | 首次部分生成（逗号分隔 scene 编号） |

## 涉及的平台 API

| api_code | 调用场景 |
|---|---|
| `svad_llm_chat` | 视频提示词生成（LLM 生成带 [图片N]/[音频N] 标记的 prompt） |
| `svad_video_create` + `svad_video_query` | 即梦 Seedance 视频生成（异步，30s 轮询，40 分钟超时） |
| `svad_tos_upload` | 音频截取后重新上传 |

## 内容安全审核

遇到 `sensitive information` → 参考 `knowledge/content_safety_guide.md` 的六原则调整 prompt

遇到 `copyright restrictions` → **自动恢复流程**（不停下来问用户）：
1. 定位触发源（失败 scene 共有的角色/道具）
2. 调用 `update_asset.py --feedback` 修改资产（改 ≥2 项视觉特征）
3. 用 `--scene-overrides` 提供新 `reference_assets` 重跑
4. 仍失败再向用户汇报

## 输出

- 结果文件：`<项目文件夹>/{产品名}_video_YYYYMMDD_HHMMSS.json`
- 蓝图回填：`generated_videos` 数组追加（仅 status=completed 时）

## 用户确认表单

视频生成完成后（status=completed 或 partial_failed），推送确认表单：

```python
ask_user_interact(
    interaction_type="svad_video_review",
    title="视频片段生成结果 - 确认",
    tabs=[
        {
            "key": "videos",
            "label": "视频片段",
            "description": "逐段预览生成的视频",
            "fields": [
                # 为每个 scene 生成 media_info 预览 + action
                {"key": "scene_1_video", "type": "media_info", "label": "场景1: {scene_name} ({duration}s)",
                 "value": {"url": "<video_url>", "name": "场景1", "media_type": "video"},
                 "accept": ["video"], "preview": True},
                {"key": "scene_1_action", "type": "select", "label": "场景1 处理",
                 "value": "approve",
                 "options": [
                     {"label": "✓ 通过", "value": "approve"},
                     {"label": "重新生成（相同 prompt）", "value": "retry"},
                     {"label": "修改 prompt 重生成", "value": "modify"}
                 ]},
                {"key": "scene_1_feedback", "type": "text", "label": "场景1 修改 prompt",
                 "placeholder": "新的视频描述提示词"},
                # ... 其他 scene 同理
            ]
        },
        {
            "key": "decision",
            "label": "整体决定",
            "fields": [
                {"key": "status_info", "type": "info",
                 "content": "**生成状态**: {status}\n**成功**: {ok}/{total} 段\n**总时长**: {sum_duration}s"},
                {"key": "final_action", "type": "select", "label": "下一步",
                 "value": "concat",
                 "options": [
                     {"label": "确认并拼接成片", "value": "concat"},
                     {"label": "修改后再拼接", "value": "modify_then_concat"},
                     {"label": "全部重新生成", "value": "regenerate_all"}
                 ]}
            ]
        }
    ],
    context={}
)
```

### 表单响应处理

- `final_action = "concat"` → 进入 sub_skill_05 拼接
- `final_action = "modify_then_concat"` → 收集需要重跑的 scene，构建 `--scene-overrides` 重跑
- `final_action = "regenerate_all"` → 全量重跑
- 单个 scene `action=retry` → `--scene-overrides '{"N": {}}'`
- 单个 scene `action=modify` → `--scene-overrides '{"N": {"prompt": "用户新 prompt"}}'`

## 注意事项

- 每个 scene 视频 4-15 秒（Seedance 2.0 限制）
- 并发 5 线程，单 scene 最长 40 分钟
- 参考音频 > 15.2s 时自动 ffmpeg 截取 + 重新上传 TOS
- partial_failed 不回填蓝图
