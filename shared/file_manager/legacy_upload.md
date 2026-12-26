# SparkClient 1.9.4 单次上传兼容

## 适用范围

旧 iOS 通过 `GET /api/v1/oss/sts/credentials/` 获取桶及域名，在取得凭证之前自行生成
`SparkClient/yyyyMMdd/UUID/文件名`。日期目录与 UUID 都无法证明上传者身份，不能把日期目录加入 STS 白名单。
健康账号、无 `X-Bundle-ID`、域名符合信任规则时，返回有效期 900 秒的专用上传凭证。
凭证只用于兼容入口，不是阿里云访问密钥。新版携带应用头，直接使用本人目录 STS。OCR 走单独的原有接口。

旧版 SDK 把普通 DNS 域名当作 CNAME，不自动在前面添加桶名。SDK 使用 OSS V1 发送单次 PUT。
代理验证签名、域名、票据、请求时间、账号是否有效、路径和长度，忽略客户端指定的访问控制或复制指令。
服务端只向当前账号的 `SparkClient/users/<用户编号>/yyyyMMdd/UUID/文件名` 写入私有对象，
使用 `x-oss-forbid-overwrite` 和 Content-MD5，再返回 ETag、请求 ID 和可用的 CRC64。
后续登记只对当前用户目录执行 HEAD，检查 UUID、文件名、大小和 MD5。历史记录仍走原来的下载逻辑。

## 本地验证和接入条件

- 测试使用 SQLite 和模拟云端响应。运行 `python manage.py test file_manager common.tests_product_scope --settings=SparkService.test_settings`。
- 默认可在原 HTTPS API 域名 `api.dreamwhale.top` 或 Django 明确列出的可信 DNS 域名使用。通配符不授权任意主机。
  独立接入时可设置 `LEGACY_SPARK_UPLOAD_HOST=upload.example.com`（仅域名），同时允许该 Host，确保证书匹配。
  HTTPS 层需禁用请求正文、授权头和安全令牌日志。多实例应使用相同 Django SECRET_KEY。
- 如果网关原来仅转发 /api/，在**同一 HTTPS 虚拟主机**上增加以下规则。将 spark_backend 换成现有 API 上游。
  不允许跳转、去掉路径、缓存或覆盖 Date、Content-Type、Authorization、Content-MD5、x-oss-*。
  设定并发与速率限制，单次正文上限为 64 MiB。

  ```nginx
  location ^~ /SparkClient/ {
      access_log off;
      client_max_body_size 64m;
      proxy_set_header Host $host;
      proxy_set_header X-Forwarded-Proto https;
      proxy_pass http://spark_backend;
  }
  ```

- 目标 OSS 权限需允许服务端写入、HEAD 和签名 GET，存储桶应设为私有。未指定 endpoint 时按 region 生成。
  在获准进行独立云端验证后检查两次同名写入返回 409、匿名请求被拒、私有读链接过期、CRC64 相符。
  OSS 的禁止覆盖行为可能受桶版本控制设置影响，不能用这个请求头代替用户目录隔离。

## 切换门槛

1. 停止旧全桶凭证签发，撤销旧权限，或等待所有已签发凭证过期后再启用新目录。旧策略允许全桶读写删除，
   只发布新代码不会撤销已发凭证。旧有效期默认 3600 秒，以实际签发值为准。
2. 旧 SDK 在内存中缓存凭证，剩余不足 300 秒时刷新。若切换期间仍使用旧凭证上传到共享日期目录，
   服务器无法证明对象归属，将拒绝登记。客户端重启或凭证刷新后需重新上传，保留原本地文件。
   不依据共享路径、MD5 或文件名直接认领孤立对象。
3. 上线前用旧版真机核对中文文件名、图片、PDF、弱网重试、登记和重新下载。
   本地测试未连接真实网关、OSS 或已发布的 iOS 二进制。

## 聊天图片和病历下载

SparkClient 1.9.4 的聊天发送逻辑会自行拼接 `https://{bucket}.{endpointHost}/{objectKey}`。
上传 SDK 使用 CNAME 直连上传主机，聊天读取会额外拼一个桶名前缀。两种 Host 都要能到达服务端。

| 用途 | 默认主机 | 处理 |
| --- | --- | --- |
| 旧端 STS | api.dreamwhale.top | 原 API 路由，使用现有登录凭证 |
| 旧端上传 | api.dreamwhale.top | `PUT /SparkClient/yyyyMMdd/UUID/文件名` |
| 旧端聊天读取 | spark-legacy.api.dreamwhale.top | `GET /SparkClient/chat/<ticket>`，授权后跳转到临时 OSS URL |

这是待核验的部署条件。本次未设置任何域名、网关或证书。独立配置上传域名时，读取主机相应变为
`spark-legacy.<LEGACY_SPARK_UPLOAD_HOST>`。需确认两个主机均有 DNS、TLS、Django Host 许可。
读取主机只转发以下路径，保留 Host，其他路径不对外提供。日志中不能保留完整票据和跳转地址。

```nginx
location ^~ /SparkClient/chat/ {
    access_log off;
    limit_except GET { deny all; }
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_pass http://spark_backend;
}
```

- 聊天返回的旧版 object_key 是包含 600 秒签名的相对读取路径。数据库保留真实私有键。只给本人名下并绑定聊天业务的记录提供此兼容路径。删除后不能再换取新地址，已经签出的 OSS URL 仍受自身有效期约束。
- 拉取聊天记录时按当前登录用户、文件编号、业务关联、删除状态批量生成新的签名地址。不会把此次生成的地址写进聊天记录。不依赖客户端回传的任意对象路径。
- 病历响应带私有签名地址时要求缓存重验证，五分钟后重新返回内容。未带签名的药箱等接口保留原缓存策略。历史附件原字段不重写。
- 若旧客户端只保留过期地址，既无本地缓存又未再次请求服务端，服务端无法主动刷新该设备里的地址。要在真机核对冷启动、清理缓存后查看历史图片、跨设备、新旧版互发、弱网重试等流程。
- 不能用 Django 示例密钥签发票据。部署应保留原有安全的 DJANGO_SECRET_KEY 与 JWT 签名设置，避免影响现有会话。缺失私有签名配置时禁止切换。
