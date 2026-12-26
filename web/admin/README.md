# Spark 管理后台

在 web/admin 执行 `pnpm install --frozen-lockfile` 和 `pnpm dev`。开发端口为 6018，/api 默认代理至本机 2026。正式构建从 VITE_API_BASE_URL 读取 API 地址。

| 命令 | 说明 |
| --- | --- |
| pnpm test | 先跑 Node 单元测试，再跑 Vitest 组件与集成测试 |
| pnpm test:customizations | 仅运行定制领域的 Node 测试 |
| pnpm test:support | 仅运行工单组件测试 |
| pnpm typecheck | Vue 和 TypeScript 类型检查 |
| pnpm build | 类型检查和生产构建 |

## 代码组织

- src/api 维护 HTTP、会话、端点与模块请求。管理端新增接口使用 /api/admin/v1/。业务对象允许有自己的 code 字段。
- src/stores/auth.ts 使用管理员资料返回的产品、能力、菜单和角色。平台动作单独检查 platform_permissions。
- src/router/routes.ts 声明页面权限、导航分组和缓存策略。菜单和路由守卫共同调用 mayVisit，写操作仍由服务端校验。
- src/features 放定价、素材、印制和定制的业务状态，src/views 放路由页面，src/components 放界面组件。
- 新增轮询请使用 src/composables/usePolling.ts。只有明确设置 keepAlive 的页面会被缓存。

角色保存和员工授权都携带加载时的授权快照。若其他管理员已经保存过修改，请重新查询后再操作。首次使用须先在对应服务端初始化权限目录，详见根目录说明。

后台 JSON 请求由 src/api/http.ts 协商 spark-admin-v1 响应格式，同时兼容历史接口。授权快照必传，旧页面需要刷新。文件下载不参与协商。

生产构建为超过 100 kB 的脚本生成 .br 和 .gz 文件，静态服务器需按 Accept-Encoding 返回相应版本，并保留原始 JS 作为回退。OSS 分片上传 SDK 在使用时加载。

同一浏览器的管理端标签页共用登录状态。另一标签页退出或切换账号时，当前标签页回到登录页。同一登录的令牌轮换会同步给其他标签页。

独立列表和抽屉通过 src/composables/useLatestRequest.ts 分别管理读取顺序。切换账号域或关闭弹窗时重置请求，避免旧结果写入新的选中项。写入请求仍需按业务使用授权快照、幂等键或版本号。成员共享关系组件 SharedRelations.vue 在服务端分页。
