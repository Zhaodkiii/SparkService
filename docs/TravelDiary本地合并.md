# TravelDiary 并入 Reference｜本地集成记录

> 2026-12-21 更新。下文是第一阶段记录。SparkClient 旧版兼容和最新全量结果请看 [1.9.4 兼容回归](SparkClient-1.9.4兼容回归.md)。本地 MySQL 已完成旧库升级与 1,326 项 Django 测试，另有 31 项 pytest 和 9 种 Swift 解码验证通过。真实通道和网关未验收。


2026-12-20 · 对应需求规格 V1.0 · 当前阶段为本地代码集成和合成数据演练。线上数据、服务、域名、证书均未改动。原 TravelDiary 服务端目录保留供比对，运行合并版不依赖它。

## 1. 项目入口

在 Reference/SparkService 维护一套 Django 项目、迁移图、用户模型、后台和任务注册。管理后台源码位于 web/admin，web/public 承载面向访客的旅行页面。预设处理、字体处理等工作进程仍有独立依赖。

| 业务 | 并入的 Django 应用 | 客户端入口，前缀 /api/v1/ |
| --- | --- | --- |
| AI | ai_runtime、ai_production | ai-runtime/、ai-production/ |
| 会员、钱包与印制 | billing、print_orders | billing/、print/ |
| 手帐 | diary_presets、diary_customizations | diary-presets/、diary-customizations/ |
| 素材 | material_library、font_library、regions | materials/、fonts/、regions/ |
| 客服、活动和邀请 | support_center、public_experience | support/、experience/，另有 /api/public/v1/ |

- 登录、刷新、退出、注销、设备、身份、短信及邮箱验证统一由 accounts 处理。邀请登记验证码仅证明联系方式，单独记录用途、有效期和尝试次数，复用短信和邮件发送器，不能兑换登录态。
- common/app_scope.py 核对声明、令牌和用户身份。旅行使用 cn.zhaodk.TravelDiary，健康使用 cn.Zhaodk.Health。药箱和健康网页沿用健康身份映射。相同联系方式不会自动跨产品合号。旧健康账号保留兼容，旅行账号必须有明确身份和设备会话。新 App 加入时必须配置身份映射并单独确认权限。
- notification_center 统一渠道、偏好、发送记录和回执。客服和定制共用 business_alerts.py 的投递、延迟、重试和无效设备处理。具体的已读、撤回和替代判断留在业务应用。
- file_manager 统一 STS 签发和附件登记。新对象按 SparkClient/users/<用户主键>/ 和 traveldiary/attachments/users/<用户主键>/ 分开。客户端使用服务端 object_prefix。新私有附件提供 600 秒签名地址，旧对象保留原访问规则。上线前须核实桶的私有读策略和历史资源权限。
- app_version 统一版本检查与行为记录。旅行不会继承健康通用升级链接。后台沿用 backoffice 的菜单、权限和用户范围过滤。/system/applications 需要 menu:system:applications 权限，GET /api/admin/v1/applications/ 仅返回绑定概览和缺失项。

## 2. 离线复验

在 Reference/SparkService 下运行。使用 Python 3.12 虚拟环境和 requirements.txt，MySQL 8 的 mysqld、mysql、mysqladmin 需在 PATH 中。全量测试还需 pytest。不要使用生产设置运行导入演练。

```bash
./scripts/rehearse_merge.sh
python3 ../TravelDiaryClient/TravelDiary/scripts/check_merged_client_contract.py
```

第一条新建私有临时目录、仅开启 Unix socket，清空传给 Django 的环境，禁止 Python 测试向外连接。执行空库迁移、模型检查、账号及钱包导入和 78 项专项测试，退出时清理本次实例。第二条使用本机 Swift 工具链校验两端公共请求契约。快速检查可使用下列命令，SQLite 跳过 MySQL 专用迁移，不能代替完整演练。

```bash
DJANGO_SETTINGS_MODULE=SparkService.test_settings .venv/bin/python manage.py test common.tests_product_scope billing.test_snapshot_import
```

两个 iOS 客户端的 Debug API 统一使用 https://diary-dev.dreamwhale.top ，通过现有 FRP 转发。可信请求地址取自 AppEnvironment.current.apiBaseURL。发布配置保留各自原域名。离线演练脚本结束后不会保留 API 服务。

## 3. 配置约定

以下为结构示例，未写入任何实际环境。两个应用只有在同一 APNs Key 获准覆盖两个 topic 时才可共享引用。每个环境需显式授权，真实设备包名决定 topic。

```json
{
  "APP_CHANNEL_BINDINGS": {
    "cn.Zhaodk.Health": {"apns":"shared_push"},
    "cn.zhaodk.TravelDiary": {"apns":"shared_push","sms":"travel_sms","email":"travel_email"}
  },
  "CHANNEL_PROFILES": {
    "shared_push":{"channel":"apns","credential_prefix":"APNS","environments":["sandbox"]},
    "travel_sms":{"channel":"sms","sign":"示例签名","otp":"示例模板","notification":"通知模板","banned":"限制模板"},
    "travel_email":{"channel":"email","sender":"otp@example.invalid","brand":"旅行","support_url":"https://example.invalid"}
  }
}
```

分别将两个顶层键对应的对象序列化为环境变量。不要把私钥放到 JSON 或前端。旅行缺少绑定会阻断对应投递，健康端保留历史默认配置。

| 配置 | 核对项 |
| --- | --- |
| APNS_AUTH_KEY_PATH、APNS_KEY_ID、APNS_TEAM_ID | 对应示例前缀。另设前缀时三项一起调整。后台未检查文件可读性、授权范围和过期状态 |
| APPLE_ALLOWED_BUNDLE_IDS、DEVICE_ACCOUNT_LOGIN_ALLOWED_BUNDLES | 检查原有白名单是否覆盖新增真实包名，Apple 登录密钥单独授权 |
| ALIYUN_SMS_ACCESS_KEY_ID、ALIYUN_SMS_ACCESS_KEY_SECRET、EMAIL_* | 公共渠道凭证独立于业务模板。需验证签名、发件人和退信处理 |
| ALIYUN_OSS_BUCKET、ALIYUN_OSS_ENDPOINT、ALIYUN_STS_ROLE_ARN、ALIYUN_ACCESS_KEY_ID、ALIYUN_ACCESS_KEY_SECRET | 校验角色允许的桶、操作和目录，禁止客户端持有长期密钥 |
| TRAVEL_REVENUECAT_PROJECT_ID、REVENUECAT_APP_ID、REVENUECAT_V2_SECRET、REVENUECAT_WEBHOOK_AUTH | 旅行支付配置。健康保留 REVENUECAT_PROJECT_ID 和 REVENUECAT_WEBHOOK_AUTHORIZATION。核对项目、环境、商品和回调重放 |
| AI_RUNTIME_ENCRYPTION_KEYS、FONT_PROCESSOR_TOKEN、MATERIAL_SYNC_* | 需要分别核对加密版本、任务处理和同步方向。演练中未连接外部处理器 |

## 4. 数据演练和验收边界

1. import_travel_accounts 读取 shared/accounts/fixtures/travel_accounts_synthetic.json，默认仅预演。显式 --apply 后写入用户、资料、身份、设备凭证与可信设备共 5 条，再执行跳过 5 条。TravelImportMap 记录来源、目标和摘要。身份缺失或冲突需人工核对。
2. import_travel_snapshot 读取 products/travel/billing/fixtures/travel_wallet_synthetic.json，先检查模型字段和项目，再根据映射重绑账号。首次写入 2 条，重跑 2 条保持不变。用例覆盖源账号主键碰巧与健康账号相同、错误归属、目标被修改和禁入临时会话。
3. 只在专用测试设置和临时库运行。禁止把生产整库直接作为输入。尚未核对历史 JSON 内嵌 ID、共享附件、历史账本与订单余额、既有种子主键冲突及未完成任务。真实迁移前应逐表制定转换规则、对账和回滚验证。

| 验证范围 | 本轮结果 |
| --- | --- |
| 结构 | 两套原始路径和项目模型集合均覆盖，合并后扫描 687 条 API 路径、279 个项目模型。仅证明注册覆盖 |
| Django / MySQL 8.1 | 空库迁移成功，无待生成迁移。support_center.GarbageObject.key 存在长唯一键兼容性警告 |
| 测试 | 全量首轮 1257 项中 12 项异常。修正后的 232 项账号等专项、127 项推送等专项、78 项空库演练通过，集合有重叠。全量未在最终代码上重跑 |
| 已复现的原有异常 | ai_config 的试用状态、启动响应、模型结构 3 项，medical 的用药计划 2 项、家庭药箱缓存期 1 项。保留待单独确认契约 |
| 前端与客户端 | 后台与公开站构建通过，后台有大包提示。健康与旅行 iOS Debug 模拟器构建通过，客户端脚本 4 项通过。Android 和 HarmonyOS 修改尚未编译 |
| 待验收 | 真机推送、真实短信邮件、第三方登录、购买与支付回调、私有桶权限、后台凭证轮换、真实数据迁移及整套部署回滚。需求中的 76 个业务场景仍需逐项签收 |
