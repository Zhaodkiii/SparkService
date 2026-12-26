# SparkService

Django、Celery 和四个 Web 工程共用这一份仓库。项目按业务职责划分源码目录，健康和旅行继续使用同一套用户模型与数据库迁移图。

| 入口 | 职责 |
| --- | --- |
| [config](config/) | settings、路由、应用注册、产品边界与测试发现 |
| [SparkService](SparkService/) | 保留原 WSGI、ASGI、Celery、settings 和测试设置入口 |
| [infrastructure](infrastructure/) | OSS、缓存、任务同步协议和执行器、日志、短信、邮件和 APNs |
| [common](common/) | 通用 HTTP 响应、异常、请求上下文和基础标识解析 |
| [shared](shared/) | accounts、authentication、permissions、notification_center、file_manager、app_version、content、regions、zdk_migration |
| [products/health](products/health/) | medical、nutrition、task_system、chat_sync、subscriptions、ai_config |
| [products/travel](products/travel/) | billing、print_orders、diary_presets、diary_customizations、resource_queue、material_library、font_library、ai_production、ai_runtime、public_experience、support_center |
| [backoffice](backoffice/) | 后台会话、员工、角色、审计、任务、版本、AI 和领域管理接口 |
| [web/admin](web/admin/) | Vue 管理后台，默认 6018 |
| [web/chat](web/chat/) | Next.js 聊天站，默认 9001 |
| [web/open](web/open/) | 开放站，默认 2028 |
| [web/public](web/public/) | 旅行本地预览，默认 6028，默认发布包不包含此站 |
| [deployment](deployment/) | 独立资源处理器及其镜像 |
| [scripts](scripts/) | 本地环境、迁移演练、依赖检查、发布包构建 |
| [tests](tests/) | 跨模块回归。各应用单元测试仍与源码同目录 |
| [docs](docs/) | [架构迁移和上线说明](docs/architecture.md)、历史兼容和验收文档 |

## 第四阶段升级

本次增加五个迁移。先阅读[投递与清理的升级、核对和回退步骤](docs/architecture.md#第四阶段投递与清理)。旧 Worker 无法识别新领取记录，需在维护窗口切换。管理端任务看板改为显示积压、待核对投递和清理失败数。

## 第三阶段升级

共享资源队列由 resource_queue 应用管理，继续使用原表。请先阅读[运行时依赖和升级说明](docs/architecture.md#第三阶段运行时依赖与业务回归)，尤其是权限名称变更、队列停写和回退顺序。运行 `python manage.py check` 可检查配置和已加载模型的跨应用依赖。

## 第二阶段升级

升级前请阅读[依赖调整与上线核对](docs/architecture.md#第二阶段上线核对)。授权写入要求提交原始授权快照。数据库迁移会检查工单清理记录是否存在超长对象键。升级演练和发布构建会拒绝跨产品导入及静态循环。

## 开发与验证

在仓库根目录使用 Python 3.12 虚拟环境和 requirements 文件。原有 `python manage.py` 与 `celery -A SparkService` 入口保持不变。本机运行说明见 [启动脚本](scripts/后台管理/README.md)。

```bash
.venv/bin/python -B scripts/check_architecture.py
DJANGO_SETTINGS_MODULE=SparkService.test_settings .venv/bin/python -B manage.py test tests.test_architecture
.venv/bin/python -B -m unittest discover -s scripts/tests
bash scripts/rehearse_merge.sh --upgrade
(cd web/admin && pnpm test && pnpm build)
(cd web/chat && pnpm contracts:check && pnpm typecheck && pnpm test)
(cd web/open && pnpm build)
(cd web/public && npm run build)
```

升级演练需要本机 MySQL 8 工具和历史提交 1c671029。脚本会创建一次性实例并禁用外部网络。仅构建检查使用 `bash scripts/deploy_sparkservice.sh --build-only`，省略参数会进入正式发布流程。
