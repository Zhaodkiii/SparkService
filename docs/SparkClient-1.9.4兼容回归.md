# SparkClient 1.9.4 未升级客户端兼容回归

客户端更新后，请按[兼容性与技术债清单](../总领文档/兼容性与技术债/README.md)逐项核对退出条件。

2026-12-21 · 旧客户端 `c7b4b60f` · 原 Reference 服务端 `1c671029` · 目标为 Reference/SparkService 本地工作副本

本轮只修改本地服务端和测试。保留旧版客户端已使用的请求体、认证头、响应字段、健康应用标识与现有账号。未连接用户的线上实例，未使用生产数据或真实通道。上线前还须核对网关、真实云权限和真机行为。

## 最终一次本地结果

| 项目 | 结果 |
| --- | --- |
| 旧代码建库、旧会话创建、升级、原数据比对、刷新令牌 | 通过 |
| Django 全量，MySQL 8.1 | 1,326 项通过，90.089 秒 |
| 独立 pytest 函数 | 31 项通过 |
| 1.9.4 Swift 原版响应模型解码 | 9 项通过 |
| 路由清单 | 222 个原路由和 117 条客户端路径检查通过，已计入 Django 测试 |
| 模型迁移与代码检查 | 无未生成迁移，服务端源码差异检查通过，保留 MySQL 长唯一键警告 |

以上为最终固定代码在新临时数据库中的结果。中间轮次曾遇到旅行模板删除外键错误，以及测试运行过程中新增 OCR 设置未被已启动进程加载的问题，均在最后一次重建实例、从旧版升级并完整执行时通过。

## 兼容处理

| 旧端行为 | 服务端处理 | 本地证据 |
| --- | --- | --- |
| 不发送 X-Bundle-ID | 读旧请求里的 bundle_id 或已验证的设备会话，拒绝冲突。健康令牌不能进入旅行接口 | common/test_sparkclient_194.py、common/tests_product_scope.py |
| 已登录用户直接打开应用 | 保留原签名设置和设备会话字段。旧令牌可以读取身份、会员、药箱与病历，刷新后继续使用；退出后访问和续期均拒绝 | scripts/legacy_upgrade_probe.py |
| 邮箱注销使用登录场景发码 | 发码时记录此前已存在的本人健康设备会话、版本、邮箱身份和用户。提交时要求有效的同一登录会话，核对绑定后在事务内一次消费。新端和旅行端保持用途隔离 | accounts/migrations/0020_emailotp_legacy_session_binding.py、accounts/tests_sparkclient_legacy.py |
| 只上报包名，不上报推送环境 | 仅旧健康设备在已授权的范围内使用原 APNs 环境。包名冲突或不可确认时停止推送 | notification_center/test_legacy_health.py |
| 自己生成 SparkClient/日期/UUID/文件名 | 旧端上传入口验证短时票据，转存本人私有目录，登记核对大小、摘要、文件名、UUID 与归属。新端仍使用对象前缀 | file_manager/test_legacy_upload.py |
| 聊天自行拼接图片 URL | 返回限时读取路径，聊天同步时批量校验所有权，重新生成地址。旧文件路径不覆盖 | file_manager/chat_links.py、chat_sync/views.py |
| 药箱与病历用 ETag 缓存 | 只对带有临时 OSS 签名的医疗响应要求重验证，避免过期链接一直命中 304。其他响应保留旧缓存期 | file_manager/private_cache.py |
| OCR 上传原始图片识别 | 与对象上传分开签发临时凭证。OCR 请求限定 RecognizeAllText 操作，未给 OCR 凭证附加对象存储权限。需以真实角色权限复核 | file_manager/tests.py |
| 检查报告存在 save 和 create 两个调用入口 | 两者复用原保存逻辑，写前检查成员权限，明细失败整单回滚。已使用的 create 入口保留 | medical/urls.py、medical/views.py |
| 旧端匿名检查版本并记录操作 | 使用健康既有配置，不匹配旅行更新地址或强制升级门槛 | common/test_sparkclient_194.py |

## 回归方法

在 Reference/SparkService 目录运行，需本机 PyMySQL、pytest、MySQL 8 工具链及 Swift。第一个脚本需要 Git 中存在旧服务端提交。第二个脚本读取同级 LookHealthClient/SparkClient/SparkClient 仓库的旧版 Swift 声明，只在临时目录运行 Swift。

```bash
./scripts/rehearse_merge.sh --upgrade
.venv/bin/python scripts/check_sparkclient_194_swift.py
```

1. 隔离演练从旧提交导出 Python 源文件，启动无 TCP 监听的临时 MySQL。旧代码先创建健康用户、有效试用、成员、病历、药箱、附件和登录令牌。再执行新迁移，使用同一账号和旧令牌请求原接口。逐字段比对原响应，单独检查新增的会话字段和随时间减少的试用秒数。比对 AI 场景键，实际刷新旧令牌并回读成员。
2. 演练旅行账号 5 条和钱包 2 条记录的预演、导入和重复导入。其后在独立测试库运行 Django 套件，再执行 Django 默认不会发现的 pytest 函数测试。
3. 核对合并前 222 个 `/api/v1/` 路由模式的处理器和原有方法。另从 1.9.4 Swift 静态路径取样，加入营养模块相对路径并替换代表性 ID，共 117 条。独立的本地 OCR 引擎未启用，不计入服务端路径。路由匹配不等于所有输入组合的业务验收。
4. 使用原版 Swift 的 BackendWrappedResponse、JSONDecoder 和数据模型解析本地接口返回。覆盖 CheckResponse、ActionResponse、DeviceRegisterResult、DeviceLoginResult、CurrentSessionResult、IdentityListResult、Summary、OCRSTSCredentialsResponse 和 ManagedFileRecord。使用 macOS Swift 工具链，未启动 App Store 二进制。
5. 上轮 6 个旧断言已按合并前实际行为和 1.9.4 模型校正。非 Pro 不应返回密钥，手动提交试用先等待审批，Pro 场景需要已激活权益，用药计划位于 medication_plan 下，原无签名药箱缓存期为 86400 秒。聊天协议样例和清单同步校正。另修正旅行空模板删除的外键顺序，保留预览确认和审计，实测重复 25 次。

## 发布前仍需确认

- **旧上传路径**。查阅 [上传与聊天网关接入说明](../file_manager/legacy_upload.md)。入口要允许 PUT，默认配置还需要 spark-legacy.api.dreamwhale.top 的读取路由、DNS 和证书。旧端单次上传兼容入口当前上限为 64 MiB，须对照实际最大附件。新服务端需要具备写入、HEAD 与签名读取权限。
- **切换期间的上传**。先处理历史全桶 STS 的签发和失效窗口。仍用旧缓存凭证直传到旧共享目录且尚未登记的对象，无法安全确认归属，需凭证刷新后重新上传。不能通过扩大公共前缀权限解决。
- **历史账号与验证码**。保留原数据库、JWT 签名设置以及有效的 Django 私钥。部署前发出的无用途邮箱验证码没有会话快照，需要重新获取。核对真实账号是否有同应用邮箱绑定、活动会话和设备记录，不能以邮箱字符串替代归属。未覆盖所有更早发行版。
- **外部服务**。核对 APNs 环境、邮件、短信、Apple 登录受众、支付回调与会员续期。对 OCR 核实 ALIYUN_OCR_STS_ROLE_ARN，未单配时沿用 ALIYUN_STS_ROLE_ARN。需实际验证云端认可动作、授权及识别结果。本地用模拟供应商检查请求和返回值，没有发送真实消息、购买或上传。
- **设备回放**。旧端实际版本至少覆盖未退出升级、换号、重启、弱网、缓存清空、过期链接后重新拉取、家庭成员共享和权限撤回。旧端仅持有过期 URL 且不再向服务端拉取时，服务端不能主动修复其本地副本。
- **数据库**。临时 MySQL 8.1 可迁移，Django 提示 support_center.GarbageObject.key 的长唯一键存在版本兼容风险。正式变更前仍需在目标版本的脱敏副本验证迁移、备份和回滚。
