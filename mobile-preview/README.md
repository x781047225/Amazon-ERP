# RICH ERP 移动端

业务入口 `/mobile/`，共用 ERP 登录、店铺权限、数据库和后台任务。完整发布与回滚见 [移动端部署文档](../MOBILE_DEPLOY.md)。

## 开发与构建

使用 Node.js 24，在仓库根目录执行：

```sh
npm ci --prefix frontend
npm --prefix mobile-preview run dev
npm --prefix mobile-preview test
npm --prefix mobile-preview run build
```

开发地址 http://127.0.0.1:5176/mobile/。先启动已有 ERP 数据库与 Redis；开发插件会启动并守护本机8788 API，复用已有数据库，不启动第二套调度器。已有8788服务直接复用，关闭开发服务只停止自己启动的API。日志在忽略的 logs/mobile-api.log。设置 ERP_MOBILE_API_PROXY 可指定外部管理的API并关闭自动启动。原桌面8787不受影响。

移动端依赖由 frontend/package-lock.json 锁定，无需另装依赖。生产构建 dist 不提交；开发源码不包含演示入口或模拟业务数据。

## 结构

- MobileApp.vue：登录、会话、PWA更新。
- BusinessApp.vue：导航、筛选、固定头尾和刷新。
- Live*.vue：实际业务页面及详情。
- mobileApi.js / live.js：同源API、错误处理及数据加载。
- AdValueEditor.vue / adAdjustments.js：新旧价格、提交与后台任务反馈。
- mobileBack.js / edgeBackGesture.js / pullGesture.js / useInfiniteRows.js：手势和列表加载。
- CustomSelect.vue / MultiFilter.vue / DateFilter.vue / MobileSheet.vue：共享筛选与弹层。
- pwa-build.mjs：静态页面壳缓存，不缓存业务接口。

## 可选局域网真机测试

lan-server.mjs 仅供本机测试，不用于生产。默认绑定127.0.0.1；手机访问需显式设置 ERP_PWA_HOST 为本机局域网地址。准备覆盖该地址的 config/mobile-pwa/server.crt、server.key 和只含测试根证书的 test-ca.mobileconfig，均不得提交。已有描述文件可通过 ERP_PWA_PROFILE 指定原路径。

保持8788 API运行，构建后执行 npm --prefix mobile-preview run lan。HTTP安装说明默认5177，HTTPS应用默认5178；可分别通过 ERP_PWA_SETUP_PORT、ERP_PWA_PORT 修改。手机需自行核对并信任测试根证书，测试结束移除。地址变化需重新核验证书，不能仅改端口或变量。不要上传私钥或浏览器登录状态。
