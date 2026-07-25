# sub_skill_01_scrape — 商品数据采集

爬取电商产品页（Shopline 等），提取商品图片和标题信息。

## 工具

使用 Bash 执行爬虫脚本（纯 HTTP 抓取公开页面，无需凭证）：

```bash
python3 <cwd>/tools/scrape_product.py "<产品URL>"
```

> 脚本位于 activate_skill 后的工作目录下。实际路径由系统注入。

## 输出

```json
{
  "url": "https://...",
  "page_type": "product",
  "title": "产品名称",
  "description": "产品描述",
  "images": ["https://...?w=1500&h=1500", ...],
  "image_count": 5
}
```

## 注意事项

- 支持产品页和分类页两种页面类型
- 自动提取最多 7 张图片
- 图片 URL 自动添加 `?w=1500&h=1500` 尺寸参数
- 抓取失败时会返回 error 字段，提示用户手动提供图片 URL
