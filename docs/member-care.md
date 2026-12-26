# 健康档案、咨询及复查计划接口

配套产品文档位于 SparkClient 仓库的 `需求文档/家庭健康工作台/`。客户端截图和页面行为由该目录维护，此处记录接口、数据边界和部署验收。

## 发布与回归

本版包含 `chat_sync` 的 0018 历史游标、0019 清空边界、0020 同步序号和 `medical` 的 0025 成员复查计划。部署前完成数据库备份和迁移计划核对，使用发布流程执行 `python manage.py migrate --noinput`，随后用 `python manage.py migrate --check` 确认无待执行迁移。复查计划新增独立表 `medical_memberrecheckplan`，已关联病历的随访记录沿用原有接口。

定向回归使用 `python manage.py test medical.tests_member_care chat_sync.tests.ai_services.test_context_builder --settings=SparkService.test_settings`。2026 年 12 月 26 日在独立测试库执行 15 项，全部通过。线上检查覆盖匿名请求拒绝、同一测试账号下的成员隔离、创建与停用计划。

## 档案

`PATCH /api/v1/medical/members/{member_id}/` 负责成员自身字段。用户确认生日后才提交 `birth_date`，值为年月日，跳过时不传默认值。保存后核对回包的成员编号和日期，刷新同一成员的档案。不得通过身高体重接口修改生日。

`PATCH /api/v1/medical/members/{member_id}/metrics/` 按成员编辑权限校验。请求只传发生变化的指标，数值最多两位小数，至少一项。

|字段|允许范围|响应中对应位置|
|---|---|---|
|weight_kg|0.1 至 1000|data.extra.weight_kg，字符串|
|height_cm|0.1 至 350|data.extra.height_cm，字符串|
|sleep_hours|0 至 24|data.sleep_hours，数值|

服务端对成员加行锁后获取与 complete-data 一致的最新档案，仅合并请求字段。首次录入为成员创建档案，已删除档案中的数据不重新展示。不同指标可独立保存，同一指标以后提交的值为准。姓名、病史等其他字段不可通过此接口写入。

## 咨询

服务端推理的 Create Run 请求支持 `run_options.use_profile` 布尔值。省略时保留既有行为。显式传 false 时只使用本轮输入、用户显式选择的文件、系统规则和语言配置。拒绝健康资源引用，跳过成员资料、历史消息、历史摘要、自定义人设和全部工具，禁止后续加载工具。此选项不删除历史记录或关闭对话同步。客户端本地推理需自行落实相同的数据隔离，不能依赖服务端推理选项。

服务端接受推理请求时固定成员编号。接受请求后若会话被换绑，使用档案的排队任务以 `chat_context_member_changed` 结束。重新选择成员应新建会话，避免将上一人的提问和回答混入新成员历史。

### 从报告带入咨询

资料引用需要匹配本轮会话的成员。客户端引用已保存报告时需保留机构、日期、指标和单位，不能把其他成员的资料作为缺失项补入。历史输入和本次测量分别标明来源。报告识别结果需先由用户核对，保存后再从档案发起咨询。自动生成回答和设备端本地通知均不等于已创建复查计划。

## 复查计划

接口前缀为 `/api/v1/medical/members/{member_id}/recheck-plans/`。读取要求查看权限，创建和修改各校验对应的写权限。协议沿用医疗模块的 code、msg、data 响应格式。

- GET 返回 data.items 数组，包含已停用和历史计划。客户端根据设备当地日历、开始日期和周期计算下一次日期。单次过期的计划也应归入已结束。
- POST 可提交下列结构。服务端返回 data 中的单条计划，含 id、member_id、active 和 updated_at。start_date 为日历日期，允许过去日期。interval_unit 支持 once、day、week、month，interval_count 为 1 到 99，单次传 1。提醒提前天数 0 到 30，设备通知授权和排程由客户端管理。
- PATCH `{id}/` 只接受布尔字段 active，返回更新后的计划。成员和计划编号不匹配时返回 404。

```json
{
  "request_id": "807ac0fd-1015-4c73-b808-a59b14f20dd2",
  "title": "复查",
  "department": "",
  "start_date": "2027-01-31",
  "interval_unit": "month",
  "interval_count": 1,
  "reminder_days": 0,
  "note": ""
}
```

同一用户、同一成员、同一 request_id 重试会返回原计划当前状态。编辑请求内容后应生成新的 request_id，复用旧编号并修改内容会返回 HTTP 409。重复提交不会恢复已停用的计划。
