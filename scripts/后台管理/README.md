# SparkService · 本地一键启停

| 服务 | 地址 |
|------|------|
| Django API | http://127.0.0.1:2026/ |
| 管理前端 | http://localhost:6018/ |
| 开放前端 | http://localhost:2028/ |
| 旅行本地站 | http://127.0.0.1:6028/ |

后台与开放站使用 pnpm，旅行本地站使用 npm 和 package-lock.json。启用 DIARY_PRESETS_LOCAL_PROCESSOR_ENABLED 时还启动模板处理器。旅行本地站不进入默认发版包。首次迁移后运行 `python manage.py seed_admin_rbac` 初始化后台权限。

## 命令

```bash
cd /Users/hua/Documents/project/Reference/SparkService

./scripts/后台管理/start.sh    # 一键启动
./scripts/后台管理/restart.sh   # 一键重启
./scripts/后台管理/stop.sh      # 停止
```

## 日志

- `scripts/后台管理/logs/backend.log`
- `scripts/后台管理/logs/frontend.log`
- `scripts/后台管理/logs/open-web.log`

开放端内容文章示例：

```text
http://localhost:2028/content/jx9hdj8ickbk0xvb?locale=zh-CN
```
