# 移动端部署与验收

移动端入口为现有 ERP 同源路径 `/mobile/`；桌面端仍为 `/`，业务接口仍为 `/api/`。本次准备代码发布，不操作生产服务器。

## 发布内容

移动端首页、统计、订单、商品、广告、个人页及详情；筛选、返回手势、下拉刷新与滚动加载；预算/竞价后台任务和前后值展示；移动端来源审计及桌面日志展示。

前后端必须同时更新。后端新增 mobile 模块，复用现有登录、店铺权限、数据库和任务系统，不需要独立移动端账号或数据库。本次移动功能无新增迁移，但仍需按通用流程应用其他待执行迁移。

## 安装与更新

沿用 [通用部署说明](DEPLOY.md) 的备份、等待在途任务完成、停启和迁移步骤。保留原配置、数据库、Redis 和授权加密密钥。

`scripts/setup.sh` 已同时构建桌面端和移动端。自定义发布流程至少执行以下构建步骤，再按现有方式迁移并重启 API 和任务进程：

```sh
npm ci --prefix frontend
uv sync --project backend --python 3.12 --frozen
npm --prefix frontend run build
npm --prefix mobile-preview run build
```

使用 Node.js 24；移动端共用 frontend/package-lock.json 锁定的 Vue/Vite 工具链。生成的 dist 不提交 Git。

**必须先构建 mobile-preview/dist，再启动或重启 API**：后端启动时检查该目录并挂载 `/mobile/`。只推送源码不会生成静态资源。生产不需要 Vite、局域网测试证书或开发端口 5176/5177/5178/8788。已有 Amazon 写任务 worker 必须运行，否则已受理的修改无法完成。

## HTTPS、路由与缓存

- `/mobile/` 和 `/api/` 转发至同一个 ERP 后端，保留路径前缀；移动入口不得回退为桌面 HTML。
- `/api/` 不得被代理/CDN缓存，不记录 Cookie、Authorization 或请求正文。
- 带 hash 的 `/mobile/assets/` 可长期缓存；移动 HTML、manifest 和 service-worker.js 应重新验证或不缓存。
- 使用 HTTPS；私有 config/local.json 的 http_allowed_hosts 应允许实际域名。受控代理传递 HTTPS 协议信息，API 只信任受控代理地址。验收登录 Cookie 的 Secure、HttpOnly、SameSite=Strict 属性。
- 同源登录无需跨域放行，前端不携带服务器密钥。X-ERP-Client: mobile 只标识来源，不授予权限。

PWA 只缓存静态页面壳，不缓存业务 API、订单、用户资料或登录响应。新版本就绪后点击应用内更新提示。iPhone 在 Safari 分享菜单中添加到主屏幕。重新登录、查询和提交需要网络。

## 本机验证

后端测试使用独立 amazon_erp_test，并会清理该测试库。不得替换为业务库，也不要并行启动两组共享该测试库的测试。测试中外部广告操作使用模拟客户端。

```sh
PYTHONPATH=backend backend/.venv/bin/python -m pytest backend/tests/test_mobile_auth.py backend/tests/test_mobile_business.py backend/tests/test_mobile_orders.py backend/tests/test_mobile_ranking.py
npm --prefix mobile-preview test
npm --prefix frontend run build
npm --prefix mobile-preview run build
backend/.venv/bin/python scripts/check_secrets.py --staged --local-db
```

敏感信息检查扫描完整 Git 暂存索引，并只读比对本机配置、加密授权及业务标识；输出仅含文件名和风险类型。三个 RICH 应用图标为逐个审核后的明确允许项，不允许任意二进制文件。

可选 UI 测试服务 backend/tests/mobile_auth_server.py 仅供独立测试库和模拟客户端使用，不能部署到生产。

## 发布验收

1. `/api/health` 正常，`/mobile/` 返回移动页面，资源无404，桌面入口正常。
2. 未登录业务接口被拒绝；登录后的店铺与模块权限与桌面一致；退出后不能继续读取接口。
3. 核对首页、统计、订单、商品、广告数据，尤其全部店铺筛选；错误不得显示为零数据。
4. 真机检查固定搜索行、刷新、滚动追加、详情右滑返回、键盘收起后的顶部及弹窗按钮。
5. 隔离测试环境检查预算/竞价原值、新值、提交后关闭弹窗、列表处理中提示和成功/失败反馈。生产只查看已有记录，不为验收擅自修改广告。
6. 桌面日志显示移动端来源；后台任务持久保存；PWA 更新后再次检查主要页面。

## 回滚与边界

保留上一版代码和匹配的前后端构建。等待外部写任务结束，再恢复匹配版本并重启；不要清空任务、日志、数据库或授权。刷新 PWA，旧壳持续残留时清理该站点缓存并重新登录。移动端没有独立数据库迁移，无需单独回退数据库。

iOS 键盘上下项导航条由系统提供，网页不能保证移除；状态栏取色和触摸手势以真机为准。进一步加载性能优化未包含在本次发布。未接入的订单归因、今日实时广告和推送通知保留未知提示，不使用演示数据替代。

## 本次验证记录（2026-12-09）

- 后端35项移动端测试、移动端34项Node测试通过。
- 桌面端类型检查与构建、移动端生产构建通过；暂存版本另行隔离构建及后端测试通过，未依赖未提交改动。
- 浏览器检查广告列表、搜索入口和预算状态颜色正常；不提交真实广告修改。
- 完整暂存版本680个文件敏感信息扫描通过，命中0项；本机证书、业务导出、演示目录、构建产物均不发布。
- 测试存在依赖弃用提示与测试夹具生命周期提示；桌面构建存在大包提醒，均非失败。真机边界及性能待办见上一节。
