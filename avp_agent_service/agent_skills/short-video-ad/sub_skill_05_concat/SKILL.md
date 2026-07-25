# sub_skill_05_concat — 视频拼接 + TOS 上传

## 目标

将多段视频 URL 按顺序拼接为完整视频，上传至火山 TOS，回写蓝图，清理本地文件。

## 执行规则

**规则 1: 系统依赖：需要安装 FFmpeg**

**规则 2: Bash timeout 建议 300000（5 分钟）**

## 步骤

### 1. 从 video-result JSON 读取（推荐）

```
run_python_script: tools/concat_upload.py
args: --video-result <video_result.json> --blueprint <蓝图路径>
```

### 2. 直接传视频 URL 列表

```
run_python_script: tools/concat_upload.py
args: --urls "https://url1.mp4,https://url2.mp4,https://url3.mp4" --blueprint <蓝图路径> --product-name "产品名"
```

### 3. stdin JSON

```
run_python_script: tools/concat_upload.py
args: --blueprint <蓝图路径>
stdin: {"urls":["https://url1.mp4","https://url2.mp4"]}
```

## 涉及的平台 API

| api_code | 调用场景 |
|---|---|
| `svad_tos_upload` | 拼接后的视频上传 CDN |

> 视频下载使用 urllib（无需注册 API），FFmpeg 拼接使用本地 subprocess。

## 输出

- stdout 第一行 = TOS CDN URL，第二行 = Markdown 链接
- **汇报给用户时使用 Markdown 链接格式**：`[点击查看成片](URL)`
- TOS key：`concat-upload/{产品名}_final_{YYYYMMDD_HHMMSS}.mp4`

## 蓝图回写

传入 `--blueprint` 时，在 `result_video_url` 数组追加：

```json
{
  "video_url": "https://cdn.xxx/concat-upload/产品名_final_YYYYMMDD_HHMMSS.mp4",
  "created_at": "2026-03-18T12:30:00+08:00"
}
```

## 注意事项

- 上传成功后自动删除本地片段文件（保留最终视频目录）
- 上传失败时保留本地文件作为兜底
- 总耗时约 1-2 分钟
