# 服务端分层迁移与管理后台验收

## 路径和兼容性

文件已迁至新的物理目录。Django 加载配置时通过 config/__init__.py 注册 shared、products/health 和 products/travel 三个源码根目录。应用仍按原有包名导入，例如 `from medical.models import Member`。同一模型使用两种模块名会导致注册冲突，禁止再用 `products.health.medical.models` 引用它。

| 原路径 | 当前路径 |
| --- | --- |
| SparkService/settings.py、urls.py、asgi.py | config/settings.py、urls.py、asgi.py，原文件保留兼容导出 |
| common/storage.py、http_cache.py、logging.py | infrastructure/storage/oss.py、cache/http.py、logging/formatters.py |
| accounts/infrastructure | infrastructure/providers |
| accounts/auth | shared/authentication 存放令牌、序列化器、手机号和会话协议。依赖账号模型的认证器留在 shared/accounts/auth |
| common/permissions.py | shared/permissions，后台授权实现由配置注入 |
| accounts、notification_center、file_manager | shared 下的同名应用 |
| medical、nutrition、chat_sync、subscriptions | products/health 下的同名应用 |
| billing、print_orders、diary_presets、material_library、diary_customizations | products/travel 下的同名应用 |
| backoffice-web、chat-web、open-web、public-web | web/admin、web/chat、web/open、web/public |

目录调整保留已有应用标签和表名。第三阶段单独迁移了 ResourceTask 的 Django 模型归属，详见本文末尾。WSGI、ASGI、Celery 和 Django 命令使用既有入口。单独运行的 Python 程序应先配置 DJANGO_SETTINGS_MODULE 并调用 django.setup()。不启动 Django 的领域工具应显式使用对应源码根目录。IDE 可直接标记三个源码根。不要给源码根添加包初始化文件，否则默认 unittest 发现可能重复加载应用。

## 发布顺序

1. 先核对目标环境，备份并沿用正常的数据库迁移流程。目录迁移无需改表、重命名应用或重建数据库。首次安装及升级时显式运行 `python manage.py seed_admin_rbac`，该命令会创建缺失目录项，并关联 Django 超级用户。已撤销的既有角色权限不会在资料查询时重建。新登记的旅行操作权限需按岗位授权。
2. 从第一阶段升级时先部署能提交授权快照的管理端，刷新已打开的旧页面，再同步更新 API、Worker 和 Beat。直接从更早版本升级需在维护窗口内切换，避免新前端访问尚未提供的路由。外部脚本、挂载、定时作业和 IDE 中写死的源码目录需要对照上表更新。不要让新旧 Python 应用目录同时出现在部署目录。镜像构建上下文保持仓库根目录，使用 deployment/preset-processor/Dockerfile。
3. Celery 结果后端未配置时使用 django-db。显式设置 Redis 等外部后端的环境保留原配置。切换结果存储前应评估存量任务、数据库容量与清理周期。任务名会落库，原始参数不会保存在 TaskResult 的参数字段。结果及报错文本仍须按数据保留规范处理。
4. 生产环境由进程管理器控制 Worker 和 Beat。只有 DEBUG 和 ADMIN_LOCAL_PROCESS_CONTROL 同时显式启用才允许后台操作本机进程。外部 Beat 的状态需从实际调度平台确认。
5. 需要回退时先暂停授权写入，配套回退 API、Worker、Beat、部署脚本和管理端，再恢复写入。权限目录变更属于持久化数据，应对照授权审计记录独立核对。

## 36 项检查对照

| 编号 | 已实施和验证的行为 | 主要落点 |
| --- | --- | --- |
| 01 | 切换角色清空选择，丢弃过期回包，加载和保存期间禁止错写 | web/admin/src/views/RBACView.vue |
| 02–03 | 资料查询只读，初始化改为显式命令。隔离 SQLite 探针中同一超级用户首次 7 次 SQL，重复 5 次，普通员工 8 次 | backoffice/session_views.py、rbac.py |
| 04 | 业务接口识别明确授予的 Django 与员工角色权限。后台角色授权不会变成 Django 管理站权限 | shared/permissions、backoffice/scope.py |
| 05 | 校验未知和禁用授权，事务锁定目标，新版管理端携带旧授权快照检测并发覆盖 | backoffice/role_views.py |
| 06–07 | 资料加载失败撤销登录，退出后旧请求失效，刷新沿用初次登录的 1 天或 30 天截止时间 | shared/authentication/staff.py、web/admin/src/stores/auth.ts |
| 08–11 | 合并 Beat 和路由任务，按当前通知活动任务名统计。展示结果来源、实际订阅队列和外部托管状态 | backoffice/task_views.py、config/settings.py |
| 12–14 | 迁移源码根目录，应用间通过授权服务、审计服务、配置与任务事件协作。静态约束禁止公共层和基础设施反向导入业务应用 | config/products.py、scripts/check_architecture.py |
| 15–16 | 共享 OSS 客户端、同步协议、执行与恢复逻辑，先排除人工重试任务再按时间取 50 条 | infrastructure/storage、infrastructure/messaging |
| 17 | 会话、账号、角色、AI、任务、版本拆分为独立视图文件，保留兼容导出 | backoffice/*_views.py |
| 18–19 | 字体、计费、素材采用 /api/admin/v1/，旧入口仍可访问同一处理函数。兼容裸业务对象及 code、msg、data 包装 | config/urls.py、web/admin/src/api |
| 20 | 应用、源码目录、产品、发布根目录统一登记，自动检查注册目录与任务覆盖 | config/products.py、tests/test_architecture.py |
| 21–23 | 提供员工查询与角色确认，路由定义导航分组及访问条件，授权产品和客户端来自服务端 | StaffRoles.vue、adminMenus.ts、router/routes.ts |
| 24 | 已启用账号按真实含义显示，按授权展示健康统计、印制订单、待处理退款和工单 | DashboardView.vue |
| 25–27 | 缓存按路由选择，标签与缓存采用完整路径，停用页面停止轮询，账号和通知用户检索忽略过期响应 | AdminLayout.vue、usePolling.ts、UsersView.vue |
| 28–30 | 列表与汇总使用同一时间范围，未获取到队列时标为未知。请求与 Pinia 共享会话状态 | task_views.py、api/session.ts |
| 31–32 | 补充项目地图、启动说明、前端与发布目录边界，区分本地预览站和发布站 | README.md、scripts、web |
| 33–34 | 定价、印制和素材抽出组合函数，定制抽出活动面板与 API。拆分定价抽屉和选择器、素材草稿和上传队列、印制详情和操作弹窗、定制列表 | web/admin/src/features |
| 35 | 组件按需加载，OSS SDK 在上传操作时加载。大脚本构建时同时生成 Brotli 和 gzip 静态压缩文件 | web/admin/vite.config.ts |
| 36 | pnpm test 覆盖 Node 和 Vitest，专项命令只运行对应测试 | web/admin/package.json |

## 第二阶段依赖复查

同一组 30 个包的静态导入从 139 条变为 111 条。原 19 对双向导入全部解除，拓扑排序也未发现更长的循环。下表按原有关系列出边界变化。

| 原双向引用 | 当前协作方式 |
| --- | --- |
| SparkService 与 chat_sync | config/asgi.py 组装路由，任务调用使用 Celery 当前应用 |
| accounts 与 ai_config | 验证设备后同步通知试用服务 |
| accounts 与 chat_sync | 会话失效后在数据库提交时通知聊天服务 |
| accounts 与 notification_center | 通知实现通过 ACCOUNT_NOTIFICATION_SERVICE 注入 |
| accounts 与 shared.authentication | 通用令牌和会话协议与账号模型认证器分离 |
| ai_config 与 chat_sync | 工具预览由聊天模块提供 |
| ai_config 与 subscriptions | 统一使用健康会员服务判断资格 |
| ai_production 与 ai_runtime | 从已声明的任务关系解析关联模型 |
| ai_production 与 billing | 制作权益由 MEMBERSHIP_PRODUCTION_BENEFIT 提供 |
| backoffice 与 notification_center | 通过共享权限接口解析产品范围 |
| billing 与 diary_customizations | 从报价关联查询有效需求，按反向关系读取资金记录 |
| billing 与 diary_presets | 模板服务判断上架状态与私人交付 |
| billing 与 font_library | 字体服务提供发布检查、封面和访问判断 |
| billing 与 material_library | 素材服务统一公开可见性和封面签名 |
| billing 与 print_orders | 会员处理完成后同步发放年度赠品，错误继续传给重试机制 |
| diary_customizations 与 diary_presets | 模板队列负责排队，定制模块负责处理交付资源 |
| diary_presets 与 material_library | 模板同步状态由配置指定的查询函数提供 |
| medical 与 nutrition | 营养目标由营养服务查询 |
| medical 与 task_system | 任务模块负责体检随访提醒的生成和查询 |

运行 `python scripts/check_architecture.py` 检查导入路径、分层和全部静态循环。升级演练和发布打包都会先执行检查。扫描只统计生产代码的跨包绝对导入，跳过测试、迁移与管理命令。Django 模型关系、信号、运行时配置仍有依赖。运行 `python manage.py check` 验证配置中服务和方法是否可用，缺失时报 `spark.E001`。运行时行为还需依赖集成测试。

## 第二阶段上线核对

- 管理端写入角色权限时必须传 `expected_permission_codes`，写入员工角色时必须传 `expected_role_codes`。初次授权也需传入读取到的空数组。快照缺失或不匹配会返回 400，需刷新确认，禁止自动覆盖。
- 管理端 JSON 请求通过 `Accept: application/json; profile=spark-admin-v1` 获取统一响应。未声明该格式的客户端保留旧响应。文件下载、204 和 304 不包装。
- `support_center.0003_guard_cleanup_key` 将待清理对象键的唯一字段改为 255 字符。若有超长旧键，迁移会主动停止，需核对原 OSS 对象和清理记录，不能直接截断。迁移前可在目标库只读检查 ``SELECT COUNT(*) FROM support_center_garbageobject WHERE CHAR_LENGTH(`key`) > 255;``。
- 生产构建中后台入口约 31.84 kB。按需加载的 OSS SDK 原始分包仍约 681 kB，Vite 仍有提示。预压缩后 Brotli 约 155 kB、gzip 约 175 kB。需在静态服务器开启对应压缩协商，并核对 Content-Encoding 和 Vary 响应头。
- 本地验证不能替代真实队列、权限目录、域名、OSS 上传、第三方通知及外部部署脚本检查。

## 第三阶段运行时依赖与业务回归

### 检查范围

- `python scripts/check_architecture.py` 覆盖 31 个包、113 条跨包直接导入。新增独立的 resource_queue 包。静态导入图没有双向边或更长的环。
- `python manage.py check` 对加载后的 25 个本地应用检查显式外键、一对一及多对多字段。23 个跨应用字段归为 11 条有向边。反向访问器、应用内部关联和 Django 自带应用不重复计入。禁止健康与旅行直接引用对方的模型，禁止共享业务直接依赖产品模型。违规返回 spark.E002，跨应用模型环返回 spark.E003。
- 静态导入图和显式模型关系图各自无环。配置注入、任务、信号、字符串查找和反向查询仍在使用。两个结果不能证明全部运行时调用都无环。配置检查覆盖通知任务 delay、会员、营养、随访、内容服务、文件业务模型、审计与注销处理函数。
- 信号和任务注册可以在无外部服务的环境核对。真实队列订阅、第三方响应、超时以及进程被终止后的恢复仍需在预发布环境验证。

### 队列迁移

1. 在维护窗口暂停上传完成、重试和处理器领取，等待已领取任务上报。备份数据库，记录排队任务数、执行中任务数及有效租约。
2. 配套部署新代码并执行完整的 `python manage.py migrate`。不要只执行 diary_presets 的迁移。0012_transfer_queue_state 移除旧模型状态，resource_queue.0001_adopt_queue 接管原表 diary_presets_resourcetask，保留原有外键、唯一约束与来源检查。已有 ContentType 原地改名，权限和绑定 ID 保持不变。
3. 外部脚本按字符串查找模型时改用 `resource_queue.ResourceTask`。Django 权限的应用前缀由 `diary_presets` 变为 `resource_queue`，只影响 ResourceTask。旧 Python 模型导入名和 enqueue 入口保留兼容导出。新代码直接引用 resource_queue。
4. 核对任务、租约及权限，执行 `python manage.py check`，再恢复处理器和上传入口。若需回退本次队列迁移，在新代码下先检查 `python manage.py migrate diary_presets 0011 --plan`，确认范围后回退至 0011_template_recycle_bin 并切回旧代码。未来有其他依赖迁移时须重新评估回退范围。
5. `bash scripts/rehearse_merge.sh --upgrade` 在独立的 MySQL 8 实例执行升级与队列回退、再升级，检查任务 ID、来源、租约、到期时间、权限和绑定。该探针仅供一次性演练库使用。

### 业务与后台

| 范围 | 修复和验证 |
| --- | --- |
| 账号注销 | 清理函数归属各业务应用。统一账号与注销单的加锁顺序。显式登记的旧客户端保留原健康侧处理，未登记范围停止。备份索引合并重复身份并标明实际总数，最多保留 10000 个主键。处理步骤抛错时尝试清理本次新增的备份文件。存储和数据库仍无分布式事务，需监控清理失败和孤立文件。 |
| 通知投递 | 单条失败不会跳过后续任务。失败记录按 1 至 60 分钟退避，依赖每分钟的 Beat 扫描重试。按投递次数和状态进行条件更新。过期的终态活动关闭发件箱记录。仍按至少一次投递设计，下游需维持幂等并监控持续失败记录。 |
| 模板与定制 | 重复入队保留已有排队时间和有效租约。下载、导入统计及计费使用同一份私有交付判定。 |
| 后台权限 | 角色范围按角色分组批量查询，不合并不同角色的授权范围。写入仅处理差集，检查旧快照和禁用项。审计记录读写均处理常见敏感字段，历史数据库原文未改写。 |
| 列表与日志 | 分页统一验证，非法页码和日期返回 400。日期筛选使用本地时区半开区间。修复黑名单数字检索同时要求文本命中的问题。 |
| 医疗后台 | 共享关系只读取当前页，三个查看入口共用分页组件。时间线合并五类有序结果并统计完整总数。成员列表关联预聚合统计和活跃绑定数。 |
| 管理端会话 | 账号切换时废弃旧请求，避免用其他标签页的令牌重试。刷新后的迟到 401 复用当前令牌。设备、黑名单、日志和医疗详情忽略旧响应。 |

主要回归文件包括 tests/test_runtime_contracts.py、tests/queue_upgrade_probe.py、backoffice/tests_medical_data.py、diary_presets/tests_resource_queue.py 及 web/admin/tests 下的 runtime.spec.ts、sharedRelations.spec.ts。

## 第四阶段投递与清理

### 升级和回退

1. 在隔离环境运行 `bash scripts/rehearse_merge.sh --upgrade`，核对历史数据升级、资源队列回退与重建、迁移漂移和独立连接并发测试。备份生产数据库，记录当前队列积压和在途投递。
2. 进入维护窗口，暂停写入、Beat 和独立清理命令，让旧 Worker 完成在途请求并停止，避免新旧版本混跑。对已发出但结果未知的旧请求先核对服务商记录。新表无法追溯旧 Worker 中断前的外部调用。
3. 用新版本运行 `python manage.py migrate --plan` 和 `python manage.py migrate`。核对 accounts.0021、notification_center.0007、support_center.0004、diary_customizations.0006 和 material_library.0013。运行 `python manage.py check`，更新管理端、API、Worker 及同地域清理容器，确认队列消费者就绪后再恢复 Beat 和流量。
4. 回退时先停发并保存领取记录、待删对象及投递回执。旧版无法消费新清理表或遵守投递占位。未完成核对前保持相关任务停用，避免直接反向迁移丢失去重依据。数据库回滚不能恢复已删除的 OSS 对象。

### 运行时边界

静态检查覆盖 31 个包和 115 条直接依赖。后台批量同步显式注册模板、素材和字体的模型、任务、快照和展示模块。Django 检查在既有配置路径、模型与外键校验之外，增加设备验证、会话失效、会员处理和同步结束四个信号的监听检查。缺失时报告 `spark.E004`。此检查只验证已接线，无法证明第三方服务可达或接收方业务正确。

### 如何判定是否可重试

| 环节 | 恢复行为 | 排查依据 |
| --- | --- | --- |
| 管理端创建通知 | 同一页面重试未确认的相同请求沿用 X-Request-ID。成功或内容改变后换号。后端按管理员和应用隔离，校验内容及解析出的收件人集合。冲突返回 409 | 刷新页面后请求号可能丢失。先核对活动和受众快照。历史空摘要记录不能比对旧内容 |
| 消息中继 | 数据库提交后唤醒失败由每分钟轮询接管。每五分钟检查超时记录。运行中的活动按收件人续约，旧执行令牌无法覆盖新结果 | 任务看板的超时数按 Outbox 更新时间统计，长活动还需核对活动心跳 |
| 用户通知、带场景的联系人通知 | DispatchClaim 对意图、收件人和渠道做唯一约束，已记录的消息直接复用。提交中断或结果未知时停止自动重复提交 | 核对意图 ID、渠道、业务 ID、服务商请求号、受理和送达回执。五分钟以上无结果的占位也计入待核对。不要直接删除占位重发 |
| 验证码和业务推送 | 验证码两分钟内的处理中记录不会被另一个任务判为中断。业务推送对明确可重试的拒绝退避，对中断或网络结果不明保留未知状态 | 核对 ChannelDelivery 和服务商回执。任务成功只代表执行完成，不能代替送达凭证 |
| 聊天事件 | 按领取者确认发布，失去租约后不会更新成功计数 | 消息总线仍可能重复，消费方应按事件标识去重 |

外部请求与本地提交无法构成同一事务。保守处理未知结果可能造成漏发。同步调用若被业务方包在更大的外层事务中，回滚也会撤销未提交的占位。生产发送宜使用持久化意图和提交后派发。通知任务结果只展示状态、任务编号及异常标记。日志中的手机号和邮箱按字段脱敏，排查时仍应限制原始业务内容的访问范围。

### 文件清理

- 工单删除与对象清理记录同事务提交。优先等待已签发的上传链接过期，清理前核对路径和存活引用。帮助图片检查草稿、已发布版本和历史版本。
- 账号注销 Worker 在独立事务前登记随机备份键。成功提交时移除预登记，意外中断留下的键至少等待 24 小时。每日清理任务先检查保留期，存储删除成功或对象已不存在后才清除对应过期指针。存储后端必须保留调用方指定的随机键。
- 私人定制沿用 OSS 同地域定时命令。先运行 `python manage.py cleanup_customizations` 预览，再由原调度运行带 `--execute` 的命令。删除请求保留一天，过期草稿 30 天，已结束定制的输入资料 90 天。临时对象至少保留 26 小时，排队和处理中任务不按临时文件清理。清理登记后无法继续访问已退役的资料，OSS 删除失败由下一轮处理。
- 工单、备份和定制共用十分钟领取租约及有上限的退避。失败记录仅存异常类型。任务看板中的文件数覆盖这三类登记表，失败和到期可能重叠。素材临时文件沿用独立的后台扫描和执行入口，每批最多十条，租约内其他执行者跳过该上传。正式共享素材不参与清理。
- 租约到期允许再次删除相同的不可复用对象键。对象存储应支持重复删除。存储版本、历史孤儿对象和跨环境共享对象仍需按实际存储策略单独盘点。
