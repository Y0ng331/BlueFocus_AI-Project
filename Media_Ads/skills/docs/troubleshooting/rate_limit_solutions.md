# Rate Limit 解决方案

## 常见限流报错

### TikTok
- **报错**: `Too Many Requests (429)`
- **解决**: 等待 60 秒后重试，或降低请求频率

### Google Ads
- **报错**: `RESOURCE_EXHAUSTED`
- **解决**: Google Ads API 每日配额限制，检查是否超出配额

### Meta
- **报错**: `(#17) User request limit reached`
- **解决**: Meta 有 App-level 和 User-level 限流，建议间隔 5 分钟重试

### Snapchat
- **报错**: `429 Too Many Requests`
- **解决**: 遵循 Retry-After header 指示的等待时间

## 通用处理策略
1. 记录限流发生时间
2. 使用指数退避策略重试（1s → 2s → 4s → 8s）
3. 不计入自愈重试次数（限流非字段错误）
