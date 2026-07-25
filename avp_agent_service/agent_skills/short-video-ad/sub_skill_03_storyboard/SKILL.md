# sub_skill_03_storyboard — 分镜脚本生成与迭代

## 目标

根据完整的创作蓝图调用外部 LLM 生成分镜脚本 JSON，支持用户反复迭代优化。

**主 agent 的职责是调用脚本和处理修改请求，不要自己写脚本内容。**

## 前置条件

完整的创作蓝图 JSON（所有 reference_image / reference_audio 已填充）。

## 步骤

### 1. 首次生成

确定保存路径：`<项目文件夹>/{产品名}_storyboard_{YYYYMMDD}_{HHmmss}.json`

```
run_python_script: tools/generate_storyboard.py
args: --blueprint <blueprint_path> --save-as <save_path>
```

> Bash timeout 建议 300000（5 分钟）

**可选参数**：`--knowledge-config '{"creation_principles":true,"camera_language":true,"narrative_beats":true,"emotion_editing":true}'`

脚本自动：读取蓝图 + 创作知识库 → 构建 prompt → LLM 生成 → 保存脚本 → 更新蓝图 `generated_scripts`

### 2. 推送分镜确认表单

生成成功后，使用 `ask_user_interact` 推送结构化分镜 Review 表单：

```python
ask_user_interact(
    interaction_type="svad_storyboard_review",
    title="分镜脚本 - 确认",
    tabs=[
        # 每个场景一个 tab（最多 5 个，超出则合并到最后一个 tab）
        {
            "key": "scene_1",
            "label": "场景1: {scene_name}",
            "description": "{scene_type} | {location} | {mood}",
            "fields": [
                {"key": "scene_1_overview", "type": "info",
                 "content": "**场景**: {location}\n**情绪**: {mood}\n**时长**: {total_duration}s\n\n---\n\n{逐镜头描述 markdown}"},
                {"key": "scene_1_action", "type": "select", "label": "场景评价",
                 "value": "approve",
                 "options": [
                     {"label": "✓ 通过", "value": "approve"},
                     {"label": "需要修改", "value": "modify"},
                     {"label": "删除此场景", "value": "delete"}
                 ]},
                {"key": "scene_1_feedback", "type": "textarea", "label": "修改意见",
                 "placeholder": "如：台词语气改柔和一些、把中景改成特写", "rows": 2}
            ]
        },
        # ... 其他场景
        {
            "key": "overall",
            "label": "整体评价",
            "fields": [
                {"key": "total_info", "type": "info",
                 "content": "**总镜头数**: {n}\n**总时长**: {total}s\n**场景数**: {scene_count}"},
                {"key": "overall_action", "type": "select", "label": "整体决定",
                 "value": "approve",
                 "options": [
                     {"label": "确认并继续（视频生成）", "value": "approve"},
                     {"label": "按修改意见迭代", "value": "iterate"},
                     {"label": "全部重新生成", "value": "regenerate"}
                 ]},
                {"key": "overall_feedback", "type": "textarea", "label": "整体调整建议",
                 "placeholder": "如：整体时长压缩到 30s、语气更活泼", "rows": 3}
            ]
        }
    ],
    context={}
)
```

### 3. 处理表单响应

- `overall_action = "approve"` → 进入 sub_skill_04
- `overall_action = "iterate"` → 收集各 scene 的 feedback，合并为修改请求，调用脚本迭代
- `overall_action = "regenerate"` → 使用 overall_feedback 作为 stdin 重新生成
- 单个 `scene_N_action = "delete"` → 从脚本中移除该场景后重新生成

### 4. 迭代优化

用户提出修改后，将请求写入临时文件：

```bash
cat > /tmp/storyboard_mod.json << 'EOF'
{"request": "用户的修改需求"}
EOF
```

```
run_python_script: tools/generate_storyboard.py
args: --blueprint <blueprint_path> --save-as <new_save_path> --based-on <current_script_path>
stdin_file: /tmp/storyboard_mod.json
```

支持的修改类型：
- 镜头级：改景别、改台词
- 场景级：换场景、插入新场景
- 整体级：调时长、改文案语气
- 素材级：改人物形象 → 需回 sub_skill_02 重新生成资产

## 涉及的平台 API

| api_code | 调用场景 |
|---|---|
| `svad_llm_chat` | 分镜脚本生成/迭代 |

## 输出

- 脚本文件：`<项目文件夹>/{产品名}_storyboard_{ts}.json`
- 蓝图更新：`generated_scripts` 数组追加记录（含 `based_on` 版本链）

## 注意事项

- 每次迭代生成新文件，不覆盖旧版本
- 脚本中的资产 URL 来自蓝图，不要手动修改
- 每个 scene 的视频时长 4-15 秒（Seedance 限制）
- `--save-as` 是必须参数
