---
name: xiaomi-naming
description: 小米广告命名 + UTM追踪助手 — 对话式生成 Campaign/Ad Group/Ad 三级命名及UTM追踪URL
author: BlueFocus
tool: test_xiaomi_naming.py
---

# 小米广告命名 + UTM 追踪助手

## 概述

对话式 Agent，根据用户自然语言描述：
1. 自动推断字段，生成 Campaign / Ad Group / Ad 三级命名
2. 从素材文件名自动解析素材大类和素材细分
3. 为落地页生成带 UTM 追踪参数的 URL

---

## 文件结构

```
xiaomi-naming-skill/
├── SKILL.md                    ← 本文件
├── test_xiaomi_naming.py       ← Agent 主程序（对话式）
├── xiaomi_naming_tool.py       ← 纯工具版（CLI 模式）
└── 小米命名规范.xlsx           ← 原始规范参考
```

---

## 启动

```bash
cd D:\Math毕设\BlueFocus\Name-skill\xiaomi-naming-skill
python test_xiaomi_naming.py
```

---

## 对话示例

```
> rn17 印尼 launch，GG VRC，素材文件是 mutiple_KSP Video_v1.mp4 和 1920x1080_KOL素材_v2.mp4
> 落地页 https://www.mi.com/id/redmi-note-17，帮我加UTM参数
> 改成泰国
> 加一组 Interest_Tech 人群
> 导出 Excel
```

---

## 命名规范

### Campaign Name
```
mktmh_{落地页}_{站点}_{国家}_{阶段}_{开始时间}-{结束时间}_{项目}_{平台}_{广告类型}_{广告目标}_{素材分类}_{预算来源}_{投放产品}_{负责人}
```

- **站点** = mi.com 对应的地区站 (如 es, id)
- **国家** = 投放目标国家 (通常与站点相同)

### Ad Group Name
```
{人群/定向包名称}
```

### Ad Name
```
{平台}_{广告类型}_{尺寸/时长}_{素材大类}_{落地页}_{投放产品}_{素材细分}_{开始时间}-{结束时间}
```

- **素材大类** = 素材文件名第一字段 (mutiple, 1080x1080, 1920x1080, 1200x628, 1080x1920)
- **素材细分** = 素材文件名第二字段 (KSP Video, KOL素材, 明星代言素材 等)

### UTM 追踪 URL
```
{原始URL}?utm_campaign=mktmh_{落地页简写}_{站点}_{国家}_{阶段}_{预算来源}_{时间}_{项目}
         &utm_channel={channel}
         &utm_source={source}
         &utm_medium={medium}
         &utm_content={广告目标}-{广告类型}
         &utm_term={人群}
```

---

## 工具清单

| 工具 | 功能 |
|------|------|
| `generate_naming` | 生成三级命名 |
| `parse_material_filenames` | 解析素材文件名→素材大类+素材细分 |
| `generate_utm_url` | 生成UTM追踪URL |
| `export_naming` | 导出Excel |

---

## 平台→UTM Channel-Source-Medium 映射

| 广告平台 | channel_source_medium |
|----------|----------------------|
| GG GDN | display_google_display |
| GG Demand Gen | display_google_display |
| GG PMAX | display_google_cross-network |
| GG Search/SEM | search_google_paid-search |
| GG YouTube/VRC/VVC | display_youtube_paid-video |
| TT (TikTok) | social_tiktok_paid-video |
| FB/IG (Meta) | social_facebook_paid-social |
| Snap | social_snapchat_paid-social |
| Twitter | social_twitter_paid-social |
| Pinterest | social_pinterest_paid-social |
| TTD | display_ttd_display |
